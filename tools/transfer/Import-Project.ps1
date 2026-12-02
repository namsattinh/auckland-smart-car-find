<#
.SYNOPSIS
  Safely applies an update produced by ChatGPT (CHATGPT_UPDATE.zip) to the project.

  Steps: unpack safely -> validate (paths, protected paths, secrets, size, syntax) -> detect conflicts (files changed on
  GitHub since the package's base commit / base hashes) -> back up -> apply on a NEW branch chatgpt/import-<time>
  -> run the project tests -> commit (and optionally push). Any failure rolls everything back. It never merges into
  the default branch and never deploys.

  Accepted packages:
    A) CHATGPT_UPDATE.json + files/<path>          (format described in CHATGPT.md; supports deletions)
    B) a full project tree containing TRANSFER_MANIFEST.json (changed/new files are detected by SHA-256)
.EXAMPLE
  & "$HOME\auckland-smart-car-finder\tools\transfer\Import-Project.ps1" -Root "$HOME\auckland-smart-car-finder" -Package "$HOME\Downloads\CHATGPT_UPDATE.zip" -Push
.EXAMPLE
  Import-Project.ps1 -Rollback 20261202-101500      # undo an earlier import
#>
[CmdletBinding()]
param(
  [string]$Root,
  [string]$Package,
  [switch]$Push,                 # push the import branch to GitHub after a successful import
  [switch]$DryRun,               # validate and report only; change nothing
  [switch]$SkipTests,            # do not run the project tests (not recommended)
  [switch]$AllowProtected,       # accept changes to protected paths (CI, deployment) - only when the owner asked
  [switch]$AllowUnknownBase,     # accept packages without base hashes / base commit (no conflict detection possible)
  [switch]$Stay,                 # stay on the import branch afterwards (default: return to the previous branch)
  [string]$Rollback              # import id to undo
)
$ErrorActionPreference = 'Stop'
Import-Module (Join-Path $PSScriptRoot 'TransferKit.psm1') -Force -DisableNameChecking

if (-not $Root) { $Root = (Resolve-Path (Join-Path $PSScriptRoot '../..')).Path }
$Root = (Resolve-Path -LiteralPath $Root).Path
$cfg = Get-TransferConfig $Root
$isGit = Test-GitRepo $Root
$importsDir = Join-Path $Root '.transfer/imports'

function Fail([string]$Message) { Write-Host "IMPORT REJECTED: $Message" -ForegroundColor Red; exit 2 }

# ---------------------------------------------------------------------------------------------------------------
if ($Rollback) {
  $stateFile = Join-Path $importsDir "$Rollback/state.json"
  if (-not (Test-Path -LiteralPath $stateFile)) { Fail "no import with id $Rollback (looked in $stateFile)" }
  $st = (Read-Utf8File $stateFile) | ConvertFrom-Json
  if ($isGit -and $st.mode -eq 'git') {
    $cur = ((Invoke-Git $Root @('rev-parse', '--abbrev-ref', 'HEAD')).Out | Select-Object -First 1)
    $merged = (Invoke-Git $Root @('merge-base', '--is-ancestor', $st.commit, 'HEAD') -AllowFail).Code -eq 0
    if ($merged -and $cur -ne $st.branch) {
      Invoke-Git $Root @('revert', '--no-edit', $st.commit) | Out-Null
      Write-Host "Reverted import $Rollback on $cur (commit $($st.commit))."
    } else {
      if ($cur -eq $st.branch) { Invoke-Git $Root @('switch', $st.original_branch) | Out-Null }
      Invoke-Git $Root @('branch', '-D', $st.branch) -AllowFail | Out-Null
      Write-Host "Deleted import branch $($st.branch); you are on $($st.original_branch)."
    }
  } else {
    foreach ($f in @($st.files)) {
      $dst = Join-Path $Root $f.path
      $bak = Join-Path $importsDir "$Rollback/backup/$($f.path)"
      if (Test-Path -LiteralPath $bak) { Copy-Item -LiteralPath $bak $dst -Force }
      elseif ($f.action -eq 'add' -and (Test-Path -LiteralPath $dst)) { Remove-Item -LiteralPath $dst -Force }
    }
    Write-Host "Restored the files of import $Rollback from its backup."
  }
  exit 0
}

if (-not $Package) { Fail 'use -Package <CHATGPT_UPDATE.zip> (or -Rollback <id>)' }
$Package = (Resolve-Path -LiteralPath $Package).Path
$id = (Get-Date).ToString('yyyyMMdd-HHmmss')
$workRoot = Join-Path ([IO.Path]::GetTempPath()) "chatgpt-import-$id"
New-Item -ItemType Directory -Force -Path $workRoot | Out-Null
$work = $workRoot
Write-Host "Importing $Package into $($cfg.project) ($Root), import id $id"

try {
  # ---- 1. unpack safely --------------------------------------------------------------------------------------
  $problems = @(Expand-ZipSafely $Package $work)
  if ($problems.Count) { Fail ($problems -join '; ') }
  # a zip may wrap everything in one top folder
  $top = @(Get-ChildItem -LiteralPath $work -Force)
  if ($top.Count -eq 1 -and $top[0].PSIsContainer) { $work = $top[0].FullName }

  # ---- 2. read the change list -------------------------------------------------------------------------------
  $changes = @(); $baseCommit = $null; $summary = 'ChatGPT update'
  $um = Join-Path $work 'CHATGPT_UPDATE.json'
  $tm = Join-Path $work 'TRANSFER_MANIFEST.json'
  if (Test-Path -LiteralPath $um) {
    $u = (Read-Utf8File $um) | ConvertFrom-Json
    $baseCommit = $u.base_commit
    if ([bool]$u.PSObject.Properties['summary'] -and $u.summary) { $summary = $u.summary }
    foreach ($f in @($u.files)) {
      $p = ($f.path -replace '\\', '/').TrimStart('/')
      $act = if ([bool]$f.PSObject.Properties['action']) { $f.action } else { 'modify' }
      $bh = if ([bool]$f.PSObject.Properties['base_sha256']) { $f.base_sha256 } else { $null }
      $src = Join-Path $work "files/$p"
      if ($act -ne 'delete' -and -not (Test-Path -LiteralPath $src)) { Fail "manifest lists $p but files/$p is missing" }
      $changes += [pscustomobject]@{ path = $p; action = $act; base = $bh; src = $src }
    }
    # files present under files/ but not listed: treat as add/modify (ChatGPT forgot to list them)
    $filesDir = Join-Path $work 'files'
    if (Test-Path -LiteralPath $filesDir) {
      foreach ($fi in Get-ChildItem -LiteralPath $filesDir -Recurse -File -Force) {
        $rel = ConvertTo-RelPath $filesDir $fi.FullName
        if (-not ($changes | Where-Object { $_.path -eq $rel })) {
          $changes += [pscustomobject]@{ path = $rel; action = 'modify'; base = $null; src = $fi.FullName }
        }
      }
    }
  } elseif (Test-Path -LiteralPath $tm) {
    $m = (Read-Utf8File $tm) | ConvertFrom-Json
    $baseCommit = $m.base_commit
    $known = @{}; foreach ($f in @($m.files)) { $known[$f.path] = $f.sha256 }
    foreach ($fi in Get-ChildItem -LiteralPath $work -Recurse -File -Force) {
      $rel = ConvertTo-RelPath $work $fi.FullName
      if ($rel -in @('TRANSFER_MANIFEST.json', 'TEST_RESULTS.json')) { continue }
      $h = Get-Sha256 $fi.FullName
      if ($known.ContainsKey($rel)) {
        if ($known[$rel] -ne $h) { $changes += [pscustomobject]@{ path = $rel; action = 'modify'; base = $known[$rel]; src = $fi.FullName } }
      } else { $changes += [pscustomobject]@{ path = $rel; action = 'add'; base = $null; src = $fi.FullName } }
    }
    $del = Join-Path $work 'DELETED.txt'
    if (Test-Path -LiteralPath $del) {
      foreach ($line in (Read-Utf8File $del) -split "`n") {
        $p = $line.Trim(); if ($p) { $changes += [pscustomobject]@{ path = $p; action = 'delete'; base = $known[$p]; src = $null } }
      }
    }
  } else {
    if (-not $AllowUnknownBase) { Fail 'the package has neither CHATGPT_UPDATE.json nor TRANSFER_MANIFEST.json (use -AllowUnknownBase to accept a bare file tree without conflict detection)' }
    foreach ($fi in Get-ChildItem -LiteralPath $work -Recurse -File -Force) {
      $changes += [pscustomobject]@{ path = (ConvertTo-RelPath $work $fi.FullName); action = 'modify'; base = $null; src = $fi.FullName }
    }
  }
  # managed files are regenerated by the kit; generated requirements are never imported
  $changes = @($changes | Where-Object { $_.path -ne 'PROJECT_REQUIREMENTS.md' })
  if ($changes.Count -eq 0) { Fail 'the package contains no changes' }

  # ---- 3. validate -------------------------------------------------------------------------------------------
  $errors = @(); $warns = @()
  foreach ($c in $changes) {
    if ($c.action -notin @('add', 'modify', 'delete')) { $errors += "$($c.path): unknown action '$($c.action)'"; continue }
    if ($c.path -match '(^|/)\.\.(/|$)' -or $c.path -match '^[A-Za-z]:' -or $c.path.StartsWith('/')) { $errors += "$($c.path): unsafe path"; continue }
    if ($c.path -match '(^|/)\.git(/|$)') { $errors += "$($c.path): .git is never touched"; continue }
    if (Test-Excluded $c.path $cfg) { $errors += "$($c.path): excluded file type (credentials, data, caches, build output or binaries)"; continue }
    if ((Test-Protected $c.path $cfg) -and -not $AllowProtected) { $errors += "$($c.path): protected path (CI/deployment); re-run with -AllowProtected only if the owner asked for this change"; continue }
    if ($c.action -ne 'delete') {
      $len = ([IO.FileInfo]$c.src).Length
      if ($len -gt ([int64]$cfg.max_file_kb * 1024)) { $errors += "$($c.path): larger than $($cfg.max_file_kb) KB"; continue }
      $bytes = [IO.File]::ReadAllBytes($c.src)
      if (-not (Test-BinaryBytes $bytes)) {
        $text = [Text.Encoding]::UTF8.GetString($bytes)
        foreach ($h in @(Find-Secrets $text)) {
          if ($h.Level -eq 'block') { $errors += "$($c.path): contains a $($h.Rule)" } else { $warns += "$($c.path): possible $($h.Rule)" }
        }
        $ext = [IO.Path]::GetExtension($c.path).ToLowerInvariant()
        if ($ext -eq '.json') { try { $null = $text | ConvertFrom-Json } catch { $errors += "$($c.path): invalid JSON" } }
        if ($ext -in @('.ps1', '.psm1')) {
          $tok = $null; $perr = $null
          [void][Management.Automation.Language.Parser]::ParseInput($text, [ref]$tok, [ref]$perr)
          if ($perr -and @($perr).Count) { $errors += "$($c.path): PowerShell syntax error: $(@($perr)[0].Message)" }
        }
      }
    }
  }

  # ---- 4. conflicts ------------------------------------------------------------------------------------------
  $conflicts = @()
  $changedSinceBase = @()
  if ($isGit -and $baseCommit) {
    if ((Invoke-Git $Root @('cat-file', '-e', "$baseCommit^{commit}") -AllowFail).Code -ne 0) {
      Invoke-Git $Root @('fetch', '-q', 'origin') -AllowFail | Out-Null
    }
    if ((Invoke-Git $Root @('cat-file', '-e', "$baseCommit^{commit}") -AllowFail).Code -eq 0) {
      $changedSinceBase = @((Invoke-Git $Root @('-c', 'core.quotepath=off', 'diff', '--name-only', $baseCommit, 'HEAD')).Out)
    } else { $warns += "base commit $baseCommit is unknown here; conflict detection uses file hashes only" }
  }
  foreach ($c in $changes) {
    $dst = Join-Path $Root $c.path
    $exists = Test-Path -LiteralPath $dst -PathType Leaf
    $cur = if ($exists) { Get-Sha256 $dst } else { $null }
    $new = if ($c.action -ne 'delete') { Get-Sha256 $c.src } else { $null }
    if ($c.action -ne 'delete' -and $cur -eq $new) { $c | Add-Member -NotePropertyName same -NotePropertyValue $true; continue }
    $c | Add-Member -NotePropertyName same -NotePropertyValue $false
    if ($c.path -in @('HANDOVER.md', 'TASKS.md', 'PROJECT_STATUS.md')) { continue }  # managed documents: last writer wins (auto blocks are regenerated)
    if ($c.base) {
      if ($exists -and $cur -ne $c.base) { $conflicts += "$($c.path): changed on GitHub since the export (and changed by ChatGPT)" }
      elseif (-not $exists -and $c.action -ne 'add') { $conflicts += "$($c.path): deleted on GitHub since the export" }
    } elseif ($c.path -in $changedSinceBase) {
      $conflicts += "$($c.path): changed on GitHub since base commit $($baseCommit.Substring(0, [Math]::Min(12, $baseCommit.Length)))"
    } elseif ($c.action -eq 'add' -and $exists) {
      $conflicts += "$($c.path): ChatGPT adds a file that already exists with different content"
    } elseif (-not $baseCommit -and $exists -and -not $AllowUnknownBase) {
      $conflicts += "$($c.path): no base hash/commit, cannot prove it is safe to overwrite"
    }
  }
  $effective = @($changes | Where-Object { -not $_.same })

  Write-Host ""
  Write-Host "Summary: $summary"
  Write-Host ("Changes: {0} ({1} unchanged skipped)" -f $effective.Count, ($changes.Count - $effective.Count))
  foreach ($c in $effective) { Write-Host ("  {0,-6} {1}" -f $c.action, $c.path) }
  foreach ($w in $warns) { Write-Warning $w }
  if ($errors.Count) { Fail ("validation failed:`n  " + ($errors -join "`n  ")) }
  if ($conflicts.Count) {
    $rep = Join-Path $importsDir "$id-conflicts.txt"
    Write-Utf8File $rep (($conflicts -join "`n") + "`n")
    Fail ("conflicts (nothing was changed; report: $rep):`n  " + ($conflicts -join "`n  ") + "`n  Fix: export again (RESUME PROJECT in ChatGPT with the new PROJECT_TRANSFER.zip) and redo the change.")
  }
  if ($effective.Count -eq 0) { Write-Host 'Nothing to change: the project already contains this update.'; exit 0 }
  if ($DryRun) { Write-Host 'Dry run: validation and conflict checks passed; nothing was changed.'; exit 0 }

  # ---- 5. backup + apply on a new branch -----------------------------------------------------------------------
  $state = [ordered]@{ id = $id; package = $Package; summary = $summary; base_commit = $baseCommit; mode = $(if ($isGit) { 'git' } else { 'files' }); files = @() }
  $bdir = Join-Path $importsDir "$id/backup"
  New-Item -ItemType Directory -Force -Path $bdir | Out-Null
  if ($isGit) {
    $dirty = @((Invoke-Git $Root @('status', '--porcelain', '--untracked-files=no')).Out | Where-Object { $_ })
    if ($dirty.Count) { Fail "the working tree has uncommitted changes; commit or save them first (Save-Progress.ps1)" }
    $state.original_branch = ((Invoke-Git $Root @('rev-parse', '--abbrev-ref', 'HEAD')).Out | Select-Object -First 1)
    $state.original_commit = ((Invoke-Git $Root @('rev-parse', 'HEAD')).Out | Select-Object -First 1)
    $state.branch = "chatgpt/import-$id"
    Invoke-Git $Root @('switch', '-q', '-c', $state.branch) | Out-Null
  }
  foreach ($c in $effective) {
    $dst = Join-Path $Root $c.path
    if (Test-Path -LiteralPath $dst) {
      $b = Join-Path $bdir $c.path
      New-Item -ItemType Directory -Force -Path (Split-Path -Parent $b) | Out-Null
      Copy-Item -LiteralPath $dst $b -Force
    }
    $state.files += [ordered]@{ path = $c.path; action = $c.action; existed = [bool](Test-Path -LiteralPath $dst) }
  }
  Write-Utf8File (Join-Path $importsDir "$id/state.json") ($state | ConvertTo-Json -Depth 5)

  $rollbackNow = {
    param($why)
    Write-Host "Rolling back: $why" -ForegroundColor Yellow
    if ($isGit) {
      Invoke-Git $Root @('reset', '-q', '--hard') -AllowFail | Out-Null
      # remove only the files this import created (never other untracked files of the owner)
      foreach ($f in $state.files) {
        $dst = Join-Path $Root $f.path
        if (-not $f.existed -and (Test-Path -LiteralPath $dst)) { Remove-Item -LiteralPath $dst -Force }
      }
      Invoke-Git $Root @('switch', '-q', $state.original_branch) -AllowFail | Out-Null
      Invoke-Git $Root @('branch', '-q', '-D', $state.branch) -AllowFail | Out-Null
    } else {
      foreach ($f in $state.files) {
        $dst = Join-Path $Root $f.path; $b = Join-Path $bdir $f.path
        if (Test-Path -LiteralPath $b) { Copy-Item -LiteralPath $b $dst -Force } elseif (-not $f.existed -and (Test-Path -LiteralPath $dst)) { Remove-Item -LiteralPath $dst -Force }
      }
    }
  }

  try {
    foreach ($c in $effective) {
      $dst = Join-Path $Root $c.path
      if ($c.action -eq 'delete') { if (Test-Path -LiteralPath $dst) { Remove-Item -LiteralPath $dst -Force } }
      else {
        New-Item -ItemType Directory -Force -Path (Split-Path -Parent $dst) | Out-Null
        Copy-Item -LiteralPath $c.src $dst -Force
      }
    }
    # ---- 6. tests -------------------------------------------------------------------------------------------
    if (-not $SkipTests) {
      Write-Host 'Running the project tests...'
      $res = @(Invoke-ProjectTests $Root $cfg)
      foreach ($r in $res) { Write-Host ("  {0}: {1} {2}" -f $r.name, $r.status, $r.detail) }
      $failed = @($res | Where-Object { $_.status -eq 'failed' })
      if ($failed.Count) { & $rollbackNow ("tests failed: " + (($failed | ForEach-Object { $_.name }) -join ', ')); Fail 'tests failed; the project is unchanged' }
      if (@($res | Where-Object { $_.status -eq 'passed' }).Count -eq 0) { Write-Warning 'no test could run on this computer; CI on GitHub will run them for the pushed branch' }
    }
    Update-ProjectDocs $Root $cfg "import $id" | Out-Null
    if ($isGit) {
      # stage ONLY what this import changed + the managed documents (never other untracked files of the owner)
      $paths = @($effective | ForEach-Object { $_.path }) + @('HANDOVER.md', 'TASKS.md', 'PROJECT_STATUS.md', 'PROJECT_REQUIREMENTS.md', 'CLAUDE.md', 'CHATGPT.md')
      foreach ($pth in ($paths | Sort-Object -Unique)) {
        $tracked = (Invoke-Git $Root @('ls-files', '--error-unmatch', '--', $pth) -AllowFail).Code -eq 0
        if ((Test-Path -LiteralPath (Join-Path $Root $pth)) -or $tracked) { Invoke-Git $Root @('add', '-A', '--', $pth) | Out-Null }
      }
      # never commit excluded files that may have appeared (defence in depth)
      $staged = @((Invoke-Git $Root @('-c', 'core.quotepath=off', 'diff', '--cached', '--name-only')).Out | Where-Object { $_ })
      foreach ($s in $staged) { if (Test-Excluded $s $cfg) { Invoke-Git $Root @('reset', '-q', '--', $s) | Out-Null } }
      $msg = "ChatGPT import ${id}: $summary`n`nImported with tools/transfer/Import-Project.ps1 (validated; tests: $(if ($SkipTests) { 'skipped' } else { 'run' }))."
      Invoke-Git $Root @('commit', '-q', '-m', $msg) | Out-Null
      $state.commit = ((Invoke-Git $Root @('rev-parse', 'HEAD')).Out | Select-Object -First 1)
      Write-Utf8File (Join-Path $importsDir "$id/state.json") ($state | ConvertTo-Json -Depth 5)
      if ($Push) {
        $p = Invoke-Git $Root @('push', '-q', '-u', 'origin', $state.branch) -AllowFail
        if ($p.Code -ne 0) { Write-Warning "push failed (the import is committed locally on $($state.branch)): $($p.Err -join ' ')" }
        else { Write-Host "Pushed $($state.branch). CI validates it on GitHub; Claude integrates it on RESUME PROJECT." }
      }
    }
  } catch {
    & $rollbackNow $_.Exception.Message
    throw
  }
  if ($isGit -and -not $Stay) { Invoke-Git $Root @('switch', '-q', $state.original_branch) | Out-Null }
  Write-Host ""
  Write-Host "IMPORT OK (id $id)$(if ($isGit) { " on branch $($state.branch) (you are on $(if ($Stay) { $state.branch } else { $state.original_branch }))" })."
  Write-Host "Undo with: Import-Project.ps1 -Root `"$Root`" -Rollback $id"
} finally {
  if (Test-Path -LiteralPath $workRoot) { Remove-Item -LiteralPath $workRoot -Recurse -Force -ErrorAction SilentlyContinue }
}
