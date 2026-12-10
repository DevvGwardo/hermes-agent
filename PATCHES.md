# Fork Patch Inventory & Convergence Roadmap (`DevvGwardo/hermes-agent`)

This file tracks the fork's patch surface against `NousResearch/hermes-agent:main` and the concrete steps to shrink it so automated upstream syncs converge without manual intervention.

## 1. Sync Automation Architecture

- **3x/day sync (`maiavm-upstream-sync.yml`):** Runs at `06:17`, `14:17`, `22:17` UTC. The merge is **stacked on the open rolling sync PR** instead of restarted from `maiavm`, so a resolution is carried forward instead of replayed from scratch. `git rerere` + `actions/cache` on `.git/rr-cache` still replays identical hunks.
- **Safe auto-merge (`maiavm-sync-automerge.yml`):** A clean merge that touches no fork-patched file is labelled `sync-safe` and merged once fork CI passes. `sync-review` (touches the patch layer, or a human `sync/upstream-*` branch) stays open.
- **Conflict preservation:** An unresolved merge is committed with markers to `bot/upstream-sync-conflict`, opened as a draft PR, and recorded on the single `sync-conflict` issue. The next run stacks on the rolling PR, not on `maiavm`.
- **Lag-based watchdog (`maiavm-sync-watchdog.yml`):** Runs 2x/day (`07:49`, `19:49` UTC), measures actual `origin/maiavm..upstream/main` commit lag, and alerts on >250 commits behind / 2-of-3 failed runs / a sync PR older than 12h / a conflict issue older than 12h. It self-heals dropped crons only when no conflict is open.
- **Fork CI (`maiavm-fork-verify.yml`):** Fast `uv run pytest` check on fork-owned/modified test suites. Inherited upstream workflows targeting `blacksmith-*` runners are disabled via GitHub API (`disabled_manually`) so they never hang PRs.
- **Local helper (`scripts/sync-upstream.ps1`):** Stacks a local `rerere`-enabled resolution on the open rolling PR (or `sync/upstream-YYYYMMDD` when there is none).

### Conflict-prone files (drive the patch-shrinking below)

The same hunks failed every run between 2026-11-28 and 2026-11-30:

| File | Why it conflicts | Direction |
|---|---|---|
| `hermes_cli/web_routers/messaging.py` | fork's `extra_env_vars` / plain-value rows vs upstream's plugin-manifest refactor | move the row generators into a fork-owned module; upstream the remaining hook |
| `hermes_cli/web_server_messaging.py` | fork's `_platform_extra_env_vars` vs upstream's `env_table` threading | same |
| `agent/command_token_source.py` | fork's profile-pinned LRU vs upstream's suspend-aware clock | upstream the patch (Tier 3) |
| `tools/mcp_tool_discovery.py` | upstream moved the module to `tools/mcp/discovery.py` | port the helper cap to the new path, adopt the shim |
| `terminal_backends/credential_files.py`, `file_sync.py`, `ssh.py`, `modal.py` (2026-12-08 sync) | upstream moved `tools/environments/*` + `tools/credential_files.py` to `terminal_backends/*` (generated shims at old paths, some modules unshimmed) and deleted `tools/mcp/lifecycle.py`/`discovery.py` into `runtime.py`/`manager.py` | port fork patches to the new homes (`credential_files` internal-state deny, MCP cap in `runtime.py`); adopt upstream ssh pidfile kill; compose file_sync profile scoping with fork bounded locks — done in the 2026-12-08 sync, see below |
| `gateway/platforms/api_server.py` | obsolete `include_editorial` comment | drop the comment (upstream has the same code) |
| `tests/gateway/test_api_server.py` | fork's autospec class vs upstream's moved test | adopt upstream's `tests/gateway/platforms/api_server/test_skills_endpoint.py` and delete the class |
| `agent/secret_scope.py`, `tools/skills_tool.py`, `terminal_backends/credential_files.py`, `file_sync.py` (2026-12-09 sync) | upstream moved the `.env` cache out of `secret_scope.py`, cached the skill scan per root, added an agent-state mount refusal and made `get_files_fn` return `SyncEntry` records (bare pairs are refused) | take upstream's structure and keep the fork's `split_env_lines`, `_requirements`, `allowed_roots`/`refused` and shared `resolve_credential_file` (the agent-state refusal sits there); two new upstream credential tests and the fork's `TestSyncBackHermesHomePolicy` follow the fork rule and the `SyncEntry` contract — done in the 2026-12-09 sync |

## 2. Prioritized Patch-Shrinking Roadmap

### Tier 1 — Zero-core removals (move to `hermes-deploy` / native upstream features)
1. **`gateway.pairing_instructions` (~46 lines across `cli-config.yaml.example`, `hermes_cli/config_defaults.py`, `hermes_cli/web_server_config.py`, `gateway/config.py`, `gateway/config_loader.py`, `gateway/run_inbound.py`, `gateway/run_inbound_unauthorized.py`):**
   Replace with upstream's native `$HERMES_HOME/locales/<lang>.yaml` overlay (`gateway.pairing.code_reply`). Eliminates edits to `cli-config.yaml.example` (100+ upstream commits/90d).
2. **`terminal.sync_back_skills` default (+3 lines in `hermes_cli/config_defaults.py`):**
   Move to `/etc/hermes/config.yaml` managed overlay written by `hermes-deploy`.
3. **`_MESSAGING_ENV_FALLBACKS` email rows (`hermes_cli/web_routers/messaging.py`):**
   Already redundant with `plugins/platforms/email/plugin.yaml::optional_env`; move remaining platform rows to plugin manifests.

### Tier 2 — Minimal-hook isolation in hot upstream files
4. **`gateway/platforms/api_server.py` `dashboard_runs` registration (22 lines → 1-line marker or plugin factory):**
   Upstream `connect()` already calls `self._wire_plugin_handlers(self._app)`. Keep the `maiavm-native-dashboard-runs` / `_dash_register` / `_dashboard_run_registry` marker for `tests/gateway/test_api_server_dashboard_runs_native.py`.
5. **`gateway/platforms/api_server_runs.py` (+131/−14 → ~10 lines):**
   Delegate `RunPromptBroker` helpers, `/secret`, and `_handle_run_clarify` branching into fork-owned `gateway/platforms/api_server_run_prompts.py`.
6. **`gateway/session_execution.py` (+35/−2 → ~6 lines):**
   Move mid-turn eviction helper into a fork-owned module.
7. **`gateway/run_agent_cache.py` (+6/−1 → 1 line):**
   Use `getattr(runtime.get("api_key"), "cache_identity", None) or str(...)`.
8. **`terminal_backends/ssh.py` test alias:** DONE in the 2026-12-08 sync — the fork's
   `_load_hermes_env_vars` alias went away with the upstream ssh adoption; tests patch
   `load_hermes_env_vars` directly.

### Tier 3 — Upstreamable general bug fixes (via neutral PRs)
- `plugins/platforms/email/plugin.yaml` (+4: `EMAIL_IMAP_PORT` in `optional_env`)
- `tools/code_execution_env.py` (+1/−1: pop `HERMES_TIMEZONE_FROM_CONFIG`)
- `tools/mcp/runtime.py` + `tools/mcp/manager.py` (`max_live_helpers` cap — re-homed in the 2026-12-08 sync when upstream deleted `lifecycle.py`/`discovery.py`; note upstream's `_store.lock` is a plain `Lock`, so the count must not re-take it)
- `agent/command_token_source.py` (LRU + profile pinning)
- `terminal_backends/file_sync.py` (`sync_back_bounded` + bounded transaction lock)
- DONE upstream in the 2026-12-08 sync (removed from this list): `.env` line-boundary
  hardening (`hermes_cli/config.py` now 0-diff via `normalize_env_value_for_write`;
  fork retains only `split_env_lines` in `agent/secret_scope.py`) and the SSH remote
  process-group kill (upstream pidfile mechanism in `terminal_backends/remote_common.py`).

### 2026-12-08 sync close-out (6,526 commits, upstream `1e1de36c`)

Merged upstream `main` into `maiavm` in one rolling-style merge (14 files / 22 hunks).
Patch surface vs upstream afterwards: 94 files. Superseded-and-dropped fork code:
ssh token kill (the `watch_cwd_marker` stream scan was restored over upstream's
pidfile kill in the review pass — finished-wrapper guard, see FORK.md),
`strip_env_line_breaks`, `_strip_inline_comment` (deleted upstream).
Ported: credential-files internal-state deny → `terminal_backends/credential_files.py`;
MCP helper cap → `tools/mcp/runtime.py` (count without re-taking `_store.lock`);
file_sync bounded locks composed under upstream profile-owner scoping.
`maiavm-fork-verify.yml` paths follow the `terminal_backends` move
(`tests/terminal_backends/test_{ssh_environment,credential_files,file_sync_bounds,file_sync_back}.py`).
