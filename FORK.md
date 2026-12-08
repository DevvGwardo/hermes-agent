# DevvGwardo/hermes-agent — the Maia VM fork

This fork is the hermes-agent build that runs on Maia VM / Nub Agent hosted VMs (provisioned by `Maia-VM/hermes-deploy`). Its changes are **fork-only**. Nothing here is proposed to or pushed to `NousResearch/hermes-agent`, and PRs from this repo must never target it.

## Branches

| Branch | What it is | Who writes it |
|---|---|---|
| `upstream` | An exact mirror of `NousResearch/hermes-agent` `main`. Never commit here. | `maiavm-upstream-sync` workflow |
| `maiavm` | What production runs: upstream plus the fork patch layer. All fork PRs target this branch. | PRs only |
| `main` | Legacy. Frozen at the pre-`maiavm` baseline (`797d8bd`) until hermes-deploy is confirmed to install from `maiavm` or a tag. Don't build on it. | Nobody |
| `sync/upstream-YYYYMMDD` | Upstream merged into `maiavm`, opened as a PR for review. | sync workflow |

GitHub opens fork PRs against the parent repo by default. When you open a PR, check that the base is **`DevvGwardo/hermes-agent` → `maiavm`**. Setting `maiavm` as the default branch (Settings → General → Default branch) makes that the default for branch pushes.

## Releases and pinning

- Production (the hermes-deploy VM image) pins a **tag** like `maiavm-2026.09.26` or an exact commit SHA. It never follows a moving branch.
- To cut a tag, run Actions → **maiavm release tag** → Run workflow on `maiavm`. It tags the current `maiavm` head as `maiavm-YYYY.MM.DD` (adding `-2`, `-3`… for more tags on the same day). The annotated tag message names the integrated upstream SHA: the workflow resolves it from the merged sync PR body (which records `Upstream commit: <sha>`), falling back to `git rev-parse origin/upstream` and then the newest mirror commit contained in `maiavm`. That makes a tag self-describing for audit and rollback.
- Before moving the fleet to a new tag, roll one canary VM with it and click through the Nub Agent app. Only then bump the pin in hermes-deploy.
- Tag names deliberately don't match `v*.*.*`, so they never trigger the inherited upstream release and installer workflows.
- If the repo secret `HERMES_DEPLOY_DISPATCH_TOKEN` is set (a PAT with `repo` scope on `Maia-VM/hermes-deploy`), the release workflow also fires a `repository_dispatch` there with `event_type: fork-release` and the new tag (plus this repo) in `client_payload`. The step is guarded by `if: env.DISPATCH_TOKEN != ''`, so tagging still succeeds when the secret has not been provisioned yet — the run summary just notes that the dispatch was skipped.

## Keeping up with upstream

Upstream moves thousands of commits a day. The `maiavm-upstream-sync` workflow
runs **3x/day** (06:17, 14:17, 22:17 UTC); you can also run it by hand and pass an
explicit upstream commit. Each run:

0. The `upstream` remote is **fetch-only**: its push URL is set to `no_push` by
   the workflow and by `scripts/sync-upstream.ps1`, so no command can write to
   `NousResearch/hermes-agent` by accident. Everything the automation writes goes
   to `origin` (this fork).
1. Mirrors upstream `main` to the `upstream` branch.
2. Resolves one upstream commit for the run (the head of `main` at start, or the
   `upstream_sha` you passed) and records its SHA in the PR body.
3. If `maiavm` already contains it, stops.
4. Otherwise merges it into the **open rolling sync PR** when one exists
   (`bot/upstream-sync` or `sync/upstream-*`), not into a fresh branch cut from
   `maiavm`. This is the important part: a conflict resolved once stays resolved,
   because the next merge is stacked on the tree that already carries the
   resolution. With no open PR it creates `bot/upstream-sync` from `maiavm`.
5. Labels the result:
   - **`sync-safe`** — the merge touches no file in the fork patch layer. A
     second workflow, `maiavm-sync-automerge`, merges it once **maiavm fork
     verify** passes. This is what keeps `maiavm` near upstream when nobody is
     watching the PR.
   - **`sync-review`** — the merge touches a fork-patched file, or the rolling
     branch is a human `sync/upstream-*` branch. Left open for review.
   - **`sync-frozen`** — add this label to a branch the bot must never advance.
6. If the merge conflicts and `git rerere` cannot replay every resolution, the
   bot commits the merge **with its conflict markers** to
   `bot/upstream-sync-conflict`, opens/updates a draft PR, and comments on the
   single **sync-conflict** tracking issue with the file list. Nothing is
   discarded, and the conflict tree is based on the current integration head.

A human resolution on the rolling branch is appended to, never force-pushed. If
`maiavm` gains a hotfix while the PR is open, the bot folds `maiavm` into the PR
head before merging upstream, so the PR's resolutions survive.

**Review and release.** `sync-safe` merges only upstream commits that touch no
fork-patched file, after fork CI. `sync-review` still needs a human. Production
is never affected by either: it pins a `maiavm-*` tag. Cut `maiavm-YYYY.MM.DD`
only after the sync PR is merged, then canary one VM before hermes-deploy's pin
moves.

**Alerts.** Set the repo secret `MAIAVM_SYNC_ALERT_WEBHOOK` (Slack, Discord, or
a Telegram webhook bridge) and/or `MAIAVM_SYNC_ALERT_TELEGRAM_TOKEN` +
`MAIAVM_SYNC_ALERT_TELEGRAM_CHAT_ID` so a blocked sync reaches a human. These are
optional and only affect alerting; without them, a conflict is visible on the run
page and the `sync-conflict` issue. `maiavm-sync-watchdog.yml` runs **2x/day**
(07:49, 19:49 UTC) and is **lag-based**: it measures the real
`origin/maiavm..upstream/main` commit lag and alerts when `maiavm` is more than
**250** commits behind, when the last sync failed with no success in **24h**,
when 2 of the last 3 runs failed, when an open sync PR has waited more than
**12h**, or when a `sync-conflict` issue has been open more than **12h**. If no
sync run has happened in 12h it self-heals by dispatching the sync — unless a
conflict issue is open, because re-dispatching a blocked merge only reproduces
the same conflict. This replaced an older time-based watchdog that let the
2026-09-28 sync sit dead for five weeks unnoticed.

**Token.** Upstream often changes `.github/workflows/*`. The default `GITHUB_TOKEN` is not allowed to push workflow changes, and PRs it opens don't trigger CI. Add a fine-grained PAT as the repo secret **`MAIAVM_SYNC_TOKEN`** with these permissions on this repo only:

- Contents: read/write
- Pull requests: read/write
- Issues: read/write
- Workflows: read/write

Without the secret the workflow still runs, but mirroring fails whenever upstream touched a workflow file.

Scheduled workflows are off by default in forks. Enable them once under the **Actions** tab.

## Fork-only CI

`maiavm-fork-verify.yml` is the fork's fast, reliable verification: on PRs and
pushes to `maiavm` it installs dependencies with `uv sync` and runs a focused
`uv run --with pytest pytest -q` suite over the fork-owned and fork-modified
surfaces — `tests/test_hermes_constants.py`, the gateway API/server, dashboard
runs and agent-cache tests, the hermes_cli config/credential/notification/web-server
tests, and `tests/terminal_backends/test_ssh_environment.py`. It replaced the inherited
upstream workflows that target `blacksmith-*` runners; those are disabled through
the GitHub API (`disabled_manually`) by the sync workflow so they never hang fork
PRs. When a new fork patch lands, add its regression test to this list.

## Resolving conflicts locally

When a sync merge conflicts, use `scripts/sync-upstream.ps1` from a clean tree:

```powershell
./scripts/sync-upstream.ps1 -UpstreamSha <sha> -Push -OpenPr
```

It enables `rerere`, adds the `upstream` remote if needed, fetches `origin/maiavm`
and `upstream/main`, reports how far the target commit is ahead, and **stacks the
merge on the open rolling sync PR** when there is one (pass `-NoStack` to start
from `origin/maiavm` instead). With no open PR it creates
`sync/upstream-YYYYMMDD`. Resolve the listed conflicts, then
`git add -A && git commit`; `-Push` pushes the branch and `-OpenPr` opens or
updates the PR into `maiavm` for you. This mirrors what the bot does in CI, so
the resolution is recorded in `.git/rr-cache` and stays in the branch history
instead of being replayed from scratch on the next sync.

## Patch inventory and convergence roadmap

`PATCHES.md` is the authoritative inventory of every line that differs from
`NousResearch/hermes-agent:main`, plus the roadmap for shrinking that surface so
syncs converge without manual intervention. It documents the sync automation
architecture (3x/day `rerere` sync, lag-based watchdog, fork CI, local helper),
the zero-core patches that belong in a plugin or hermes-deploy's managed config,
minimal-hook isolation for hot upstream files, and upstreamable bug fixes to
contribute as neutral PRs. Consult it before adding a core patch — if a patch
isn't listed there, add it, and check whether a plugin or managed config can
carry it instead. Keep this file and `PATCHES.md` in sync when the automation or
the patch surface changes.

## Keeping the patch layer thin

Every line that differs from upstream is a potential conflict on each sync. The
per-file inventory and plan to shrink it live in `PATCHES.md`.

- **SaaS-specific behaviour** (Nub wording, defaults, extra dashboard routes) belongs in a plugin installed by hermes-deploy (see `plugins/` and the dashboard plugin routers under `/api/plugins/<name>`), or in the managed-scope config (`/etc/hermes/config.yaml`, `hermes_cli/managed_scope.py`) that hermes-deploy writes on each VM. It does not belong in core files here.
- **Core patches** are only for things a plugin can't do. Keep each one small and conventional-commit titled, and list it below so sync conflicts are easy to reason about.

### Current core patches (on top of `upstream`)

- **Install and CI fixes:** `scripts/install.sh` npm retry and error capture; sandbox Node CA and nodedir; CI noreply email mapping. These are the fork's original 6 commits.
- **Dashboard API for the Nub Agent app** (PR #2):
  - skill readiness in `GET /api/skills`;
  - memory write-approval REST;
  - per-platform toolset toggle;
  - `gateway.pairing_instructions` — since the 2026-11-04 sync this is an OVERRIDE in
    front of upstream's `gateway.pairing.code_reply` i18n key, not a replacement of the
    message. Upstream's key (a locale overlay under `$HERMES_HOME/locales/<lang>.yaml`)
    is the migration target; do not re-add a second hard-coded message beside it;
  - `POST /api/pairing/deny`;
  - messaging catalog `extra_env_vars` and plain values for non-secret rows. Upstream
    moved the per-platform card metadata (`name`/`description`/`docs_url`/`env_vars`) to
    the plugin registry (`dashboard_*` fields on `PlatformEntry`); the fork only adds the
    `extra_env_vars` tail and the plain-value rule. Never re-introduce the deleted
    `_PLATFORM_OVERRIDES` platform entries for platforms that have a plugin;
  - opt-in secret and clarify prompts on `/v1/runs`. Upstream added authority runs with
    their own durable admission; the fork's broker serves direct runs only and
    `_handle_run_clarify` routes between the two.
- **Notification bell API for the Nub Agent app** (maiavm-desktop#17): `GET /api/notifications` and `POST /api/notifications/read` (`hermes_cli/web_routers/notifications.py`), plus the inbox and GitHub poller in `hermes_cli/notifications_bus.py`. Core because plugin routes skip dashboard auth. The only edits to upstream files are the router mount in `hermes_cli/web_server.py` and the poller start/stop, which since the 2026-11-04 sync live in `hermes_cli/web_server_app.py::standalone_lifespan` (upstream moved the lifespan there). `HERMES_NOTIFICATIONS_GITHUB=0` turns the poller off.
- **Dashboard runs API for the Nub chat** (`/v1/dashboard/runs`): `gateway/platforms/run_buffer.py` and `gateway/platforms/dashboard_runs.py`, registered by one block in `APIServerAdapter.connect()` right after `self._app["api_server_adapter"] = self`. hermes-deploy used to patch this onto every VM (its "runs overlay"); the `maiavm-native-dashboard-runs` comment in that block tells its installer and overlay repair to stop. Keep that marker string, and the `_dash_register` / `_dashboard_run_registry` names, which older repair scripts on VMs check before patching. The two modules started byte-identical to hermes-deploy's `scripts/_overlay-files/` copies; change them here from now on, and only after every VM on a native tag runs a repair script that honours the marker (otherwise an old script rewrites them from its embedded copy at the next gateway start). The stream also carries `message.segment` (`index`, 1-based) where a mid-turn assistant-text run closes, so the dashboard renders each part of one reply as its own bubble; hermes-deploy infers the same break from `tool.started` for agents that predate the marker. Session control rides the same transport: `GET`/`POST /v1/dashboard/sessions/{session_id}/control` drive `GoalManager` (`goal.set` / `pause` / `resume` / `clear` / `status`, plus `subgoal.add` / `remove` / `clear`; the platform relay sends `{action, args: {text?, index?}}`; `goal.gate*` stays on the typed slash command because a gate runs a shell command), every mutation appends `session.control.update` to the session's live runs, and a run with an active goal calls `evaluate_after_turn` after each turn and runs the continuation on the same agent (`HERMES_DASHBOARD_GOAL_MAX_CONTINUATIONS`, default 8). `POST /v1/dashboard/runs` also accepts `source` (`user` / `dashboard` / `subagent`) and `parent_session_id`; a `subagent` run records lineage, defaults its own `subagent:<uuid>` session, never advances the parent's goal, and `GET /v1/dashboard/sessions/{id}/subagents` lists it. The direct `/v1/dashboard/subagents` surface (`POST {session_id?, goal, parent_run_id?, context?}` -> `run_id` + `child_session_id`, `GET` list/status, `POST …/{run_id}/stop`, `POST …/{run_id}/steer`) is what hermes-deploy's `/api/chat/subagents` proxy calls; `session_id` there is the parent chat and the child always gets its own session. Tests: `tests/gateway/test_api_server_dashboard_runs_native.py` and `tests/gateway/test_dashboard_sessions_control.py`; end-to-end smokes (images, profile secret scope, secret/clarify prompts, inline delegation) in `scripts/nub-smoke/`, run from the repo root with the venv python. Since 2026-10-15 hermes-deploy no longer patches anything onto VMs, so these modules are the only copy.
- **SSH backend stops the remote command on a timeout or interrupt** (`terminal_backends/ssh.py`): since the 2026-12-08 sync this is upstream's pidfile mechanism — every command runs under `record_exec_group` (records its shell PID, honors a `.stop` marker for the kill-before-record race), and `_kill_process` launches `exec_group_kill_script(pidfile)` over a second ssh session via the detached, reaped `launch_remote_kill`, tracked in `_pending_remote_kills` and awaited in `cleanup()` before the ControlMaster closes. The fork's earlier token mechanism (five review rounds, Cube-verified) was retired in that sync as superseded, but its finished-wrapper guard was restored on top of the pidfile kill in the same sync's review pass: `_BoundedOutputCollector.watch_cwd_marker` (stream-time closing-cwd-marker scan, attached in `_wait_for_process`) lets `_kill_process` spare a wrapper that already finished — what holds the channel then is a background job that must survive — and launches at most one remote kill per handle. The other fork delta in this area is bounded teardown: `sync_back_bounded()` (wall clock + bounded transaction lock) in `terminal_backends/file_sync.py`, called from the ssh/modal/daytona `cleanup()` paths, composed with upstream's profile-owner scoping, with all sync-back knobs resolved on the calling thread inside the owner scope. Tests: `TestRemoteKillOnTimeout` (behavior-level against the pidfile mechanism, incl. finished-wrapper) and the real-process `test_exec_group_*` tests in `tests/terminal_backends/test_ssh_environment.py`, plus `tests/terminal_backends/test_file_sync_bounds.py`.
