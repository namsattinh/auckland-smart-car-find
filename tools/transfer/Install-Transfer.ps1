<#
.SYNOPSIS
  Installs (or updates) the Dual AI Project Transfer kit in another project, e.g. NASDAQ Scanner or a new project.
  Copies tools/transfer, creates transfer.config.json (detected test commands and version file), the managed
  documents (existing files are never overwritten; only their AUTO blocks are added), the GitHub workflow and the
  .gitignore entries. Nothing is committed unless -Commit is given.
.EXAMPLE
  pwsh tools/transfer/Install-Transfer.ps1 -Target ../nasdaq-scanner-v2 -Project "NASDAQ Scanner" -Repository namsattinh/nasdaq-scanner-v2 -Commit
#>
[CmdletBinding()]
param(
  [Parameter(Mandatory = $true)][string]$Target,
  [string]$Project,
  [string]$Repository,
  [string]$DefaultBranch,
  [string]$CiWorkflow = 'CI',
  [string]$OwnerLanguage = 'Vietnamese',
  [switch]$Commit
)
$ErrorActionPreference = 'Stop'
$kit = $PSScriptRoot
Import-Module (Join-Path $kit 'TransferKit.psm1') -Force -DisableNameChecking
$Target = (Resolve-Path -LiteralPath $Target).Path
if (-not $Project) { $Project = Split-Path -Leaf $Target }

# 1. kit files (always refreshed: the kit is the same everywhere)
$dst = Join-Path $Target 'tools/transfer'
foreach ($rel in @('TransferKit.psm1', 'Export-Project.ps1', 'Import-Project.ps1', 'Save-Progress.ps1', 'Install-Transfer.ps1', 'README.md')) {
  $src = Join-Path $kit $rel
  if (Test-Path -LiteralPath $src) { New-Item -ItemType Directory -Force -Path $dst | Out-Null; Copy-Item -LiteralPath $src (Join-Path $dst $rel) -Force }
}
foreach ($sub in @('templates', 'tests')) {
  New-Item -ItemType Directory -Force -Path (Join-Path $dst $sub) | Out-Null
  Get-ChildItem -LiteralPath (Join-Path $kit $sub) -File | ForEach-Object { Copy-Item -LiteralPath $_.FullName (Join-Path $dst "$sub/$($_.Name)") -Force }
}

# 2. project configuration (kept if it exists)
$cfgPath = Join-Path $Target 'transfer.config.json'
if (-not (Test-Path -LiteralPath $cfgPath)) {
  if (-not $DefaultBranch) {
    $DefaultBranch = 'main'
    if (Test-GitRepo $Target) {
      $h = (Invoke-Git $Target @('symbolic-ref', '--short', 'refs/remotes/origin/HEAD') -AllowFail).Out | Select-Object -First 1
      if ($h -and $h -match '/(.+)$') { $DefaultBranch = $Matches[1] }
      else {
        $cur = (Invoke-Git $Target @('symbolic-ref', '--short', 'HEAD') -AllowFail).Out | Select-Object -First 1
        if ($cur -in @('main', 'master')) { $DefaultBranch = $cur }
        elseif ((Invoke-Git $Target @('rev-parse', '--verify', '-q', 'master') -AllowFail).Code -eq 0) { $DefaultBranch = 'master' }
      }
    }
  }
  $tests = @(); $versions = @(); $reqs = @()
  foreach ($r in @('docs/REQUIREMENTS.md', 'REQUIREMENTS.md', 'docs/MASTER_INSTRUCTION.md')) { if (Test-Path -LiteralPath (Join-Path $Target $r)) { $reqs += $r } }
  $pyRoots = @('.', 'backend') | Where-Object { (Test-Path -LiteralPath (Join-Path $Target "$_/pyproject.toml")) -or (Test-Path -LiteralPath (Join-Path $Target "$_/requirements.txt")) }
  foreach ($pr in $pyRoots) {
    $venv = if ($pr -eq '.') { '.venv' } else { '../.venv' }
    $tests += [ordered]@{ name = "python ($pr)"; cwd = $pr; unix = "if [ -x $venv/bin/python ]; then $venv/bin/python -m pytest -q; else python3 -m pytest -q; fi"; windows = "python -m pytest -q"; requires = @('python3') }
  }
  Get-ChildItem -LiteralPath $Target -Recurse -Filter pubspec.yaml -Depth 3 -ErrorAction SilentlyContinue | Select-Object -First 1 | ForEach-Object {
    $tests += [ordered]@{ name = 'flutter'; cwd = (ConvertTo-RelPath $Target $_.DirectoryName); unix = 'flutter test'; windows = 'flutter test'; requires = @('flutter') }
  }
  if (Test-Path -LiteralPath (Join-Path $Target 'package.json')) { $tests += [ordered]@{ name = 'node'; cwd = '.'; unix = 'npm test --silent'; windows = 'npm test --silent'; requires = @('npm') } }
  foreach ($cand in @(@{ path = 'scanner/__init__.py'; pattern = '__version__ = "(.+)"' }, @{ path = 'backend/acf/__init__.py'; pattern = '__version__ = "(.+)"' },
      @{ path = 'pyproject.toml'; pattern = '(?m)^version\s*=\s*"(.+)"' }, @{ path = 'package.json'; pattern = '"version"\s*:\s*"(.+?)"' }, @{ path = 'VERSION'; pattern = '^\s*(\S+)' })) {
    if (Test-Path -LiteralPath (Join-Path $Target $cand.path)) { $versions += $cand }
  }
  $cfg = [ordered]@{
    project = $Project; slug = (($Project.ToLowerInvariant() -replace '[^a-z0-9]+', '-').Trim('-')); repository = $Repository
    default_branch = $DefaultBranch; ci_workflow = $CiWorkflow; owner_language = $OwnerLanguage
    requirements_sources = $reqs; version_files = $versions; test_commands = $tests
    protected_paths = @('.github/workflows/', 'deployment/', 'deploy/', 'infra/'); exclude = @(); keep = @(); max_file_kb = 2048
  }
  Write-Utf8File $cfgPath ($cfg | ConvertTo-Json -Depth 6)
  Write-Host "Created transfer.config.json (review the detected test commands)."
}
$cfgObj = Get-TransferConfig $Target

# 3. workflow
$wf = Join-Path $Target '.github/workflows/transfer.yml'
if (-not (Test-Path -LiteralPath $wf)) {
  $ci = if ([bool]$cfgObj.PSObject.Properties['ci_workflow']) { $cfgObj.ci_workflow } else { 'CI' }
  $t = (Get-KitTemplate 'transfer.yml').Replace('{{CI_WORKFLOW}}', $ci).Replace('{{DEFAULT_BRANCH}}', $cfgObj.default_branch)
  Write-Utf8File $wf $t
}

# 4. .gitignore
$gi = Join-Path $Target '.gitignore'
$giText = if (Test-Path -LiteralPath $gi) { Read-Utf8File $gi } else { '' }
if ($giText -notmatch '(?m)^\.transfer/') { Write-Utf8File $gi ($giText.TrimEnd() + "`n# Dual AI transfer kit (local state and packages; never committed)`n.transfer/`ntransfer-out/`n!transfer/inbox/*.zip`n") }
New-Item -ItemType Directory -Force -Path (Join-Path $Target 'transfer/inbox') | Out-Null
$keep = Join-Path $Target 'transfer/inbox/README.md'
if (-not (Test-Path -LiteralPath $keep)) { Write-Utf8File $keep "Upload CHATGPT_UPDATE.zip here (GitHub: Add file -> Upload files). The Transfer workflow imports it into a chatgpt/import-* branch and removes it from this folder.`n" }

# 5. managed documents (CLAUDE.md gets the protocol block; existing text is kept)
$claude = Join-Path $Target 'CLAUDE.md'
if (-not (Test-Path -LiteralPath $claude)) { Write-Utf8File $claude "# CLAUDE.md - instructions for Claude Code on $Project`n" }
Update-ProjectDocs $Target $cfgObj 'kit installed' | Out-Null

if ($Commit -and (Test-GitRepo $Target)) {
  Invoke-Git $Target @('add', 'tools/transfer', 'transfer.config.json', '.github/workflows/transfer.yml', '.gitignore', 'transfer/inbox/README.md', 'PROJECT_REQUIREMENTS.md', 'PROJECT_STATUS.md', 'HANDOVER.md', 'TASKS.md', 'CHATGPT.md', 'CLAUDE.md') | Out-Null
  Invoke-Git $Target @('commit', '-q', '-m', 'Add the Dual AI Project Transfer kit (tools/transfer)') | Out-Null
  Write-Host 'Committed (not pushed).'
}
Write-Host "Transfer kit $KitVersion installed in $Target."
