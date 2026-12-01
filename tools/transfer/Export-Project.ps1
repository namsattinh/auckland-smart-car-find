<#
.SYNOPSIS
  Packages the project for ChatGPT: source, requirements, status, unfinished work, open tasks and test results
  -> PROJECT_TRANSFER.zip. Credentials, keys, .env files, databases, caches, dependencies and build output are left out.
.EXAMPLE
  & "$HOME\auckland-smart-car-finder\tools\transfer\Export-Project.ps1" -Root "$HOME\auckland-smart-car-finder"
#>
[CmdletBinding()]
param(
  [string]$Root,
  [string]$OutFile,
  [switch]$RunTests,              # run the project's test commands now (tools that are missing are reported as skipped)
  [string]$TestResultsJson,       # or take results recorded elsewhere (e.g. by CI)
  [string]$Note = 'export',
  [switch]$NoDocUpdate,           # do not rewrite the managed documents in the working tree (CI uses this)
  [switch]$Pull                   # git pull --ff-only first (keeps the export in sync with GitHub)
)
$ErrorActionPreference = 'Stop'
Import-Module (Join-Path $PSScriptRoot 'TransferKit.psm1') -Force -DisableNameChecking

if (-not $Root) { $Root = (Resolve-Path (Join-Path $PSScriptRoot '../..')).Path }
$Root = (Resolve-Path -LiteralPath $Root).Path
$cfg = Get-TransferConfig $Root
Write-Host "Exporting $($cfg.project) from $Root"

if ($Pull -and (Test-GitRepo $Root)) {
  $r = Invoke-Git $Root @('pull', '--ff-only', '-q') -AllowFail
  if ($r.Code -ne 0) { Write-Warning "git pull failed (continuing with the local copy): $($r.Err -join ' ')" }
}

if ($TestResultsJson) {
  $tr = (Read-Utf8File $TestResultsJson) | ConvertFrom-Json
  $res = if ([bool]$tr.PSObject.Properties['results']) { $tr.results } else { $tr }
  Save-TestResults $Root $res 'provided'
} elseif ($RunTests) {
  Write-Host 'Running tests...'
  $res = Invoke-ProjectTests $Root $cfg
  foreach ($r in $res) { Write-Host ("  {0}: {1} {2}" -f $r.name, $r.status, $r.detail) }
  Save-TestResults $Root $res "local run ($([Environment]::OSVersion.Platform))"
}

# managed documents: always regenerated for the package; written back to the working tree unless -NoDocUpdate
$stage = Join-Path ([IO.Path]::GetTempPath()) ("acf-transfer-" + [guid]::NewGuid().ToString('N'))
New-Item -ItemType Directory -Force -Path $stage | Out-Null
try {
  $docRoot = $Root
  if ($NoDocUpdate) {
    # work on a copy of the documents only
    foreach ($d in @('PROJECT_REQUIREMENTS.md', 'PROJECT_STATUS.md', 'HANDOVER.md', 'TASKS.md', 'CHATGPT.md', 'CLAUDE.md', 'transfer.config.json')) {
      $src = Join-Path $Root $d
      if (Test-Path -LiteralPath $src) { Copy-Item -LiteralPath $src (Join-Path $stage $d) }
    }
  }
  $facts = Update-ProjectDocs $Root $cfg $Note
  $sel = Get-ProjectFiles $Root $cfg

  $files = @(); $secretExcluded = @(); $warnings = @()
  foreach ($rel in $sel.Files) {
    $full = Join-Path $Root $rel
    $bytes = [IO.File]::ReadAllBytes($full)
    if (-not (Test-BinaryBytes $bytes)) {
      $hits = @(Find-Secrets ([Text.Encoding]::UTF8.GetString($bytes)))
      if (@($hits | Where-Object { $_.Level -eq 'block' }).Count -gt 0) {
        $secretExcluded += [pscustomobject]@{ path = $rel; reason = (($hits | Where-Object { $_.Level -eq 'block' } | ForEach-Object { $_.Rule }) -join ', ') }
        continue
      }
      foreach ($h in $hits) { $warnings += "$rel : possible $($h.Rule)" }
    }
    $files += [pscustomobject]@{ path = $rel; sha256 = (Get-BytesSha256 $bytes); bytes = $bytes.Length }
  }

  $tests = Get-TestResults $Root
  $manifest = [ordered]@{
    format = 'project-transfer/1'
    kit_version = $KitVersion
    project = $cfg.project
    repository = $cfg.repository
    version = $facts.Version
    branch = $facts.Git.Branch
    base_commit = $facts.Git.Commit
    uncommitted_changes = @($facts.Git.Dirty)
    created_utc = (Get-Date).ToUniversalTime().ToString('yyyy-MM-dd HH:mm:ss') + ' UTC'
    open_tasks = @($facts.Tasks.Open)
    read_first = @('HANDOVER.md', 'TASKS.md', 'PROJECT_STATUS.md', 'PROJECT_REQUIREMENTS.md', 'CHATGPT.md')
    reply_with = 'CHATGPT_UPDATE.zip as described in CHATGPT.md'
    files = $files
    excluded = @($sel.Skipped | ForEach-Object { [ordered]@{ path = $_.Path; reason = $_.Reason } }) + @($secretExcluded)
    warnings = $warnings
  }
  $extra = @{
    'TRANSFER_MANIFEST.json' = ($manifest | ConvertTo-Json -Depth 6)
    'TEST_RESULTS.json'      = $(if ($tests) { $tests | ConvertTo-Json -Depth 6 } else { '{"results": [], "note": "no test results recorded"}' })
  }

  if (-not $OutFile) {
    $dl = Join-Path $HOME 'Downloads'
    $OutFile = if ((Test-IsWindows) -and (Test-Path -LiteralPath $dl)) { Join-Path $dl 'PROJECT_TRANSFER.zip' } else { Join-Path $Root 'transfer-out/PROJECT_TRANSFER.zip' }
  }
  New-ZipFromFiles $OutFile $Root ($files | ForEach-Object { $_.path }) $extra

  if ($NoDocUpdate) {
    # restore the working-tree documents exactly as they were (CI must not leave modified files behind)
    foreach ($d in @('PROJECT_REQUIREMENTS.md', 'PROJECT_STATUS.md', 'HANDOVER.md', 'TASKS.md', 'CHATGPT.md', 'CLAUDE.md', 'transfer.config.json')) {
      $copy = Join-Path $stage $d; $dst = Join-Path $Root $d
      if (Test-Path -LiteralPath $copy) { Copy-Item -LiteralPath $copy $dst -Force } elseif (Test-Path -LiteralPath $dst) {
        if ($d -ne 'CLAUDE.md') { Remove-Item -LiteralPath $dst -Force }
      }
    }
  }
} finally {
  Remove-Item -LiteralPath $stage -Recurse -Force -ErrorAction SilentlyContinue
}

$kb = [Math]::Round(([IO.FileInfo](Resolve-Path -LiteralPath $OutFile).Path).Length / 1KB)
Write-Host ""
Write-Host "PROJECT_TRANSFER.zip ready: $OutFile ($kb KB, $($files.Count) files, version $($facts.Version), commit $($facts.Git.Commit))"
if ($secretExcluded.Count) { Write-Warning ("Left out because they look like secrets: " + (($secretExcluded | ForEach-Object { $_.path }) -join ', ')) }
if ($warnings.Count) { Write-Warning ("Check (kept): " + ($warnings -join '; ')) }
Write-Host "Upload it to ChatGPT and say: RESUME PROJECT"
