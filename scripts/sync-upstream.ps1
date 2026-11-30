<#
.SYNOPSIS
Resolve upstream sync conflicts locally for DevvGwardo/hermes-agent (maiavm).

.DESCRIPTION
Fetches NousResearch/hermes-agent:main, enables git rerere, and stacks the next
upstream merge on the open rolling sync PR when there is one. Stacking matters:
resolving a conflict on a fresh branch cut from origin/maiavm throws away the
resolution the open PR already carries, so the next run conflicts again.

With no open sync PR it creates sync/upstream-YYYYMMDD from origin/maiavm.
#>
param(
    [string]$UpstreamSha = "",
    [switch]$Push,
    [switch]$OpenPr,
    [switch]$NoStack
)

$ErrorActionPreference = "Stop"

function Invoke-Git {
    param([Parameter(ValueFromRemainingArguments = $true)][string[]]$Args)
    & git @Args
    if ($LASTEXITCODE -ne 0) { throw "git $($Args -join ' ') failed with exit code $LASTEXITCODE" }
}

$status = git status --porcelain
if ($status) {
    throw "Working tree is not clean. Commit or stash changes first."
}

git config rerere.enabled true
git config rerere.autoupdate true
if (-not (git config user.name))  { git config user.name  "sync" }
if (-not (git config user.email)) { git config user.email "sync@localhost" }

if (-not (git remote | Where-Object { $_ -eq "upstream" })) {
    git remote add upstream https://github.com/NousResearch/hermes-agent.git
}
# Fork-only: an accidental `git push upstream` must fail locally.
git remote set-url --push upstream "no_push"

Write-Host "Fetching origin/maiavm and upstream/main..."
git fetch --no-tags origin maiavm
git fetch --no-tags upstream main

$targetSha = if ($UpstreamSha) { $UpstreamSha } else { (git rev-parse refs/remotes/upstream/main).Trim() }
$maiavmSha = (git rev-parse origin/maiavm).Trim()
$behind = (git rev-list --count "origin/maiavm..$targetSha").Trim()
Write-Host "Target upstream SHA: $targetSha ($behind commits ahead of origin/maiavm)"

if ([int]$behind -eq 0) {
    Write-Host "maiavm is already up to date."
    exit 0
}

# Prefer the open rolling PR as the integration head. It already carries the
# resolutions from earlier runs; starting from maiavm would replay them.
$branch = ""
$prNumber = ""
$stacked = $false
if (-not $NoStack) {
    $prJson = gh pr list --repo DevvGwardo/hermes-agent --base maiavm --state open `
        --json number,headRefName,labels | ConvertFrom-Json
    $pr = $prJson | Where-Object {
        ($_.headRefName -eq "bot/upstream-sync" -or $_.headRefName -like "sync/upstream-*") -and
        -not ($_.labels.name -contains "sync-frozen")
    } | Select-Object -First 1
    if ($pr) {
        $branch = $pr.headRefName
        $prNumber = "$($pr.number)"
        git fetch --no-tags origin "refs/heads/$branch"
        if ($LASTEXITCODE -eq 0) {
            $candidate = (git rev-parse "FETCH_HEAD").Trim()
            git merge-base --is-ancestor $maiavmSha $candidate
            if ($LASTEXITCODE -eq 0) {
                $stacked = $true
                Write-Host "Stacking on open sync PR #$prNumber ($branch)."
                Invoke-Git checkout -B $branch $candidate
            } else {
                git merge-base --is-ancestor $candidate $maiavmSha
                if ($LASTEXITCODE -eq 0) {
                    Write-Host "maiavm already contains $branch; starting from origin/maiavm."
                    $branch = ""
                    $prNumber = ""
                } else {
                    Write-Host "Open PR #$prNumber has diverged from maiavm; folding maiavm in first."
                    Invoke-Git checkout -B $branch $candidate
                    git merge --no-ff --no-commit $maiavmSha
                    if ($LASTEXITCODE -eq 0) {
                        Invoke-Git commit --no-verify --no-edit -m "sync: fold maiavm into the rolling sync branch"
                        $stacked = $true
                    } else {
                        git merge --abort
                        $branch = ""
                        $prNumber = ""
                    }
                }
            }
        }
    }
}

if (-not $branch) {
    $date = (Get-Date).ToUniversalTime().ToString("yyyyMMdd")
    $branch = "sync/upstream-$date"
    Invoke-Git checkout -B $branch origin/maiavm
}

git merge --no-ff --no-commit $targetSha
$mergeExit = $LASTEXITCODE

$conflicts = git diff --name-only --diff-filter=U
if ($conflicts) {
    Write-Warning "Unresolved conflicts in:"
    $conflicts | ForEach-Object { Write-Warning "  - $_" }
    Write-Host ""
    Write-Host "Resolve the conflicts above, run 'git add -A && git commit', then push and open a PR to maiavm."
    Write-Host "The merge is left in progress on $branch, so nothing is lost."
    exit 1
}
if ($mergeExit -ne 0) {
    throw "git merge failed with exit code $mergeExit and no conflicted paths."
}

$date = (Get-Date).ToUniversalTime().ToString("yyyyMMdd")
Invoke-Git commit --no-verify --no-edit -m "sync: merge upstream main into maiavm ($date)"
Write-Host "Merge committed cleanly on branch $branch."

# A stacked branch is a fast-forward; a bot branch rebuilt from maiavm may have
# rewritten history, so use a lease there.
if ($stacked) {
    Invoke-Git push origin "HEAD:$branch"
} else {
    Invoke-Git push --force-with-lease origin "HEAD:$branch"
}

if ($OpenPr) {
    if ($prNumber) {
        gh pr edit $prNumber --repo DevvGwardo/hermes-agent --body "Local upstream sync to ``$targetSha`` ($behind commits)."
    } else {
        gh pr create --repo DevvGwardo/hermes-agent --base maiavm --head $branch `
            --title "sync: merge upstream main into maiavm ($date)" `
            --body "Local upstream sync to ``$targetSha`` ($behind commits)."
    }
}
