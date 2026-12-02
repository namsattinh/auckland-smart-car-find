<#
  Dual AI Project Transfer kit (Claude Code <-> standard ChatGPT), shared functions.
  Works on Windows PowerShell 5.1 and PowerShell 7+ (Windows, Linux, macOS). No OpenAI API, no Codex.
  GitHub (git) is the source of truth; the ZIP files are only the transport between the two assistants.
#>
Set-StrictMode -Version 2.0
$ErrorActionPreference = 'Stop'

$script:KitVersion = '1.0.0'

# ---------------------------------------------------------------------------------------------------------------
# small helpers
function Write-Utf8File([string]$Path, [string]$Text) {
  $dir = Split-Path -Parent $Path
  if ($dir -and -not (Test-Path -LiteralPath $dir)) { New-Item -ItemType Directory -Force -Path $dir | Out-Null }
  [IO.File]::WriteAllText($Path, $Text, (New-Object Text.UTF8Encoding($false)))
}

function Read-Utf8File([string]$Path) {
  if (-not (Test-Path -LiteralPath $Path)) { return $null }
  return [IO.File]::ReadAllText($Path, [Text.Encoding]::UTF8)
}

function Get-Sha256([string]$Path) { (Get-FileHash -LiteralPath $Path -Algorithm SHA256).Hash.ToLowerInvariant() }

function Get-BytesSha256([byte[]]$Bytes) {
  $h = [Security.Cryptography.SHA256]::Create()
  try { return (($h.ComputeHash($Bytes) | ForEach-Object { $_.ToString('x2') }) -join '') } finally { $h.Dispose() }
}

function ConvertTo-RelPath([string]$Root, [string]$Full) {
  $r = (Resolve-Path -LiteralPath $Root).Path.TrimEnd('\', '/')
  $f = $Full
  if ($f.StartsWith($r, [StringComparison]::OrdinalIgnoreCase)) { $f = $f.Substring($r.Length).TrimStart('\', '/') }
  return ($f -replace '\\', '/')
}

function Get-Prop($Obj, [string]$Name, $Default = $null) {
  if ($null -eq $Obj) { return $Default }
  if ($Obj -is [Collections.IDictionary]) { if ($Obj.Contains($Name)) { return $Obj[$Name] } else { return $Default } }
  $p = $Obj.PSObject.Properties[$Name]
  if ($p) { return $p.Value } else { return $Default }
}

function Test-IsWindows { return ([IO.Path]::DirectorySeparatorChar -eq '\') }

function Invoke-Git([string]$Root, [string[]]$GitArgs, [switch]$AllowFail) {
  $old = $ErrorActionPreference; $ErrorActionPreference = 'Continue'
  try {
    $out = & git -C $Root @GitArgs 2>&1
    $code = $LASTEXITCODE
  } finally { $ErrorActionPreference = $old }
  $std = @($out | Where-Object { $_ -isnot [Management.Automation.ErrorRecord] } | ForEach-Object { "$_" })
  $err = @($out | Where-Object { $_ -is [Management.Automation.ErrorRecord] } | ForEach-Object { "$_" })
  if ($code -ne 0 -and -not $AllowFail) { throw "git $($GitArgs -join ' ') failed: $(($err + $std) -join "`n")" }
  if ($code -ne 0) { $std = @() }   # failed command: no stdout to interpret (stderr is in .Err)
  return [pscustomobject]@{ Code = $code; Out = $std; Err = $err }
}

function Test-GitRepo([string]$Root) {
  if (-not (Get-Command git -ErrorAction SilentlyContinue)) { return $false }
  return ((Invoke-Git $Root @('rev-parse', '--is-inside-work-tree') -AllowFail).Code -eq 0)
}

# ---------------------------------------------------------------------------------------------------------------
# configuration
$script:DefaultExclude = @(
  # version control, tools, caches, dependencies, build output
  '.git/', '.venv/', 'venv/', 'env/', 'node_modules/', '__pycache__/', '.pytest_cache/', '.ruff_cache/', '.mypy_cache/',
  '.dart_tool/', '.gradle/', '.idea/', '.vscode/', 'build/', 'dist/', 'coverage/', '.cache/', 'transfer-out/', '.transfer/',
  'transfer/inbox/',
  # packages and binaries
  '*.zip', '*.apk', '*.aab', '*.whl', '*.tar.gz', '*.tgz', '*.exe', '*.dll', '*.so', '*.dylib', '*.pyc', '*.class',
  # data
  '*.db', '*.db-wal', '*.db-shm', '*.db.gz', '*.sqlite', '*.sqlite3', 'backups/', '*.log',
  # credentials and keys
  '.env', '.env.*', '*.env', '*.pem', '*.key', '*.p12', '*.pfx', '*.jks', '*.keystore', '*.ppk', 'key.properties',
  'id_rsa*', 'id_dsa*', 'id_ecdsa*', 'id_ed25519*', '*_rsa', '*_rsa.pub', 'credentials*.json', '*secret*.json',
  '*.secrets', 'secrets/', '.netrc', '.npmrc', '.pypirc', 'local.properties', '.claude/settings.local.json'
)
$script:DefaultKeep = @('.env.example', '*.env.example')

function Get-TransferConfig([string]$Root) {
  $path = Join-Path $Root 'transfer.config.json'
  $cfg = $null
  if (Test-Path -LiteralPath $path) { $cfg = (Read-Utf8File $path) | ConvertFrom-Json }
  if (-not $cfg) { $cfg = [pscustomobject]@{} }
  $defaults = [ordered]@{
    project = (Split-Path -Leaf $Root); slug = (Split-Path -Leaf $Root); repository = '';
    requirements_sources = @(); version_files = @(); test_commands = @(); exclude = @(); keep = @();
    protected_paths = @('.github/workflows/', 'deployment/'); max_file_kb = 2048; default_branch = 'main';
    owner_language = 'English'
  }
  foreach ($k in $defaults.Keys) {
    if (-not ([bool]$cfg.PSObject.Properties[$k])) { $cfg | Add-Member -NotePropertyName $k -NotePropertyValue $defaults[$k] }
  }
  return $cfg
}

# glob -> regex for repo-relative forward-slash paths. 'dir/' = directory anywhere; patterns without '/' match the name.
function Test-PathMatch([string]$Rel, [string]$Pattern) {
  $p = $Pattern
  if ($p.EndsWith('/')) {
    $d = [regex]::Escape($p.TrimEnd('/')).Replace('\*', '[^/]*')
    return ($Rel -match "(^|/)$d/")
  }
  $rx = '^' + [regex]::Escape($p).Replace('\*\*', '.*').Replace('\*', '[^/]*').Replace('\?', '.') + '$'
  if ($p.Contains('/')) { return ($Rel -match $rx) }
  return ((Split-Path -Leaf $Rel) -match $rx)
}

function Test-Excluded([string]$Rel, $Config) {
  foreach ($k in @($script:DefaultKeep + @($Config.keep))) { if ($k -and (Test-PathMatch $Rel $k)) { return $false } }
  foreach ($x in @($script:DefaultExclude + @($Config.exclude))) { if ($x -and (Test-PathMatch $Rel $x)) { return $true } }
  return $false
}

function Test-Protected([string]$Rel, $Config) {
  foreach ($x in @($Config.protected_paths)) { if ($x -and (Test-PathMatch $Rel $x)) { return $true } }
  return $false
}

# ---------------------------------------------------------------------------------------------------------------
# secret detection (content). 'block' findings stop an export/import; 'warn' findings are reported.
$script:SecretRules = @(
  @{ level = 'block'; name = 'private key'; rx = '-----BEGIN [A-Z ]*PRIVATE KEY-----' },
  @{ level = 'block'; name = 'AWS access key'; rx = 'AKIA[0-9A-Z]{16}' },
  @{ level = 'block'; name = 'GitHub token'; rx = '(ghp|gho|ghu|ghs|ghr)_[A-Za-z0-9]{36,}|github_pat_[A-Za-z0-9_]{40,}' },
  @{ level = 'block'; name = 'API secret key'; rx = '\bsk-(ant-|proj-)?[A-Za-z0-9_-]{32,}' },
  @{ level = 'block'; name = 'Slack token'; rx = 'xox[abprs]-[A-Za-z0-9-]{10,}' },
  @{ level = 'block'; name = 'Google API key'; rx = 'AIza[0-9A-Za-z_-]{35}' },
  @{ level = 'warn'; name = 'hard-coded credential'; rx = '(?i)\b(password|passwd|api[_-]?key|secret|token)\b\s*[:=]\s*["''][^"''\s$\{]{12,}["'']' }
)

function Find-Secrets([string]$Text) {
  $hits = @()
  foreach ($r in $script:SecretRules) {
    if ($Text -match $r.rx) { $hits += [pscustomobject]@{ Level = $r.level; Rule = $r.name } }
  }
  return $hits
}

function Test-BinaryBytes([byte[]]$Bytes) {
  $n = [Math]::Min($Bytes.Length, 8000)
  for ($i = 0; $i -lt $n; $i++) { if ($Bytes[$i] -eq 0) { return $true } }
  return $false
}

# ---------------------------------------------------------------------------------------------------------------
# file selection: tracked + untracked-not-ignored files (unfinished work included), minus exclusions
function Get-ProjectFiles([string]$Root, $Config) {
  $rels = @()
  if (Test-GitRepo $Root) {
    $rels = (Invoke-Git $Root @('-c', 'core.quotepath=off', 'ls-files', '-co', '--exclude-standard')).Out
  } else {
    $rels = Get-ChildItem -LiteralPath $Root -Recurse -File -Force | ForEach-Object { ConvertTo-RelPath $Root $_.FullName }
  }
  $kept = New-Object System.Collections.Generic.List[string]
  $skipped = New-Object System.Collections.Generic.List[object]
  foreach ($rel in ($rels | Sort-Object -Unique)) {
    if (-not $rel) { continue }
    $full = Join-Path $Root $rel
    if (-not (Test-Path -LiteralPath $full -PathType Leaf)) { continue }   # deleted in the working tree
    if (Test-Excluded $rel $Config) { $skipped.Add([pscustomobject]@{ Path = $rel; Reason = 'excluded pattern' }); continue }
    $len = ([IO.FileInfo]$full).Length
    if ($len -gt ([int64]$Config.max_file_kb * 1024)) { $skipped.Add([pscustomobject]@{ Path = $rel; Reason = "larger than $($Config.max_file_kb) KB" }); continue }
    $kept.Add($rel)
  }
  return [pscustomobject]@{ Files = $kept.ToArray(); Skipped = $skipped.ToArray() }
}

# ---------------------------------------------------------------------------------------------------------------
# project facts
function Get-ProjectVersion([string]$Root, $Config) {
  foreach ($v in @($Config.version_files)) {
    $t = Read-Utf8File (Join-Path $Root $v.path)
    if ($t -and $t -match $v.pattern) { return $Matches[1] }
  }
  return 'unknown'
}

function Get-GitFacts([string]$Root) {
  if (-not (Test-GitRepo $Root)) { return [pscustomobject]@{ Branch = 'n/a'; Commit = 'n/a'; Dirty = @(); Log = @() } }
  $branch = (Invoke-Git $Root @('rev-parse', '--abbrev-ref', 'HEAD') -AllowFail).Out | Select-Object -First 1
  $commit = (Invoke-Git $Root @('rev-parse', 'HEAD') -AllowFail).Out | Select-Object -First 1
  if (-not $branch) { $branch = ((Invoke-Git $Root @('symbolic-ref', '--short', 'HEAD') -AllowFail).Out | Select-Object -First 1) }
  if ((-not $branch -or $branch -eq 'HEAD') -and $env:TRANSFER_BRANCH) { $branch = $env:TRANSFER_BRANCH }   # detached checkout in CI
  if (-not $branch) { $branch = 'none' }
  if (-not $commit) { $commit = 'none (no commits yet)' }
  $dirty = @((Invoke-Git $Root @('-c', 'core.quotepath=off', 'status', '--porcelain') -AllowFail).Out | Where-Object { $_ })
  $log = @((Invoke-Git $Root @('log', '-12', '--date=short', '--pretty=format:%h %ad %s') -AllowFail).Out)
  return [pscustomobject]@{ Branch = $branch; Commit = $commit; Dirty = $dirty; Log = $log }
}

function Get-Tasks([string]$Root) {
  $t = Read-Utf8File (Join-Path $Root 'TASKS.md')
  $open = @(); $done = @()
  if ($t) {
    foreach ($line in ($t -split "`n")) {
      if ($line -match '^\s*[-*] \[ \] (.+)$') { $open += $Matches[1].Trim() }
      elseif ($line -match '^\s*[-*] \[[xX]\] (.+)$') { $done += $Matches[1].Trim() }
    }
  }
  return [pscustomobject]@{ Open = $open; Done = $done }
}

# ---------------------------------------------------------------------------------------------------------------
# tests
function Invoke-ProjectTests([string]$Root, $Config) {
  $results = @()
  foreach ($tc in @($Config.test_commands)) {
    $cmd = if (Test-IsWindows) { Get-Prop $tc 'windows' } else { Get-Prop $tc 'unix' }
    if (-not $cmd) { $cmd = Get-Prop $tc 'run' }
    $need = @(Get-Prop $tc $(if (Test-IsWindows) { 'requires_windows' } else { 'requires_unix' }) (Get-Prop $tc 'requires' @()))
    $tcName = Get-Prop $tc 'name' 'tests'
    $tcCwd = Get-Prop $tc 'cwd' '.'
    $missing = @($need | Where-Object { $_ -and -not (Get-Command $_ -ErrorAction SilentlyContinue) -and -not (Test-Path -LiteralPath (Join-Path $Root $_)) })
    if (-not $cmd -or $missing.Count -gt 0) {
      $results += [pscustomobject]@{ name = $tcName; status = 'skipped'; detail = "tool not available: $($missing -join ', ')"; seconds = 0 }
      continue
    }
    $cwd = Join-Path $Root $tcCwd
    $sw = [Diagnostics.Stopwatch]::StartNew()
    $old = $ErrorActionPreference; $ErrorActionPreference = 'Continue'
    Push-Location -LiteralPath $cwd
    try {
      if (Test-IsWindows) { $out = & cmd.exe /c $cmd 2>&1 } else { $out = & bash -lc $cmd 2>&1 }
      $code = $LASTEXITCODE
    } finally { Pop-Location; $ErrorActionPreference = $old }
    $tail = (@($out | ForEach-Object { "$_".Trim() } | Where-Object { $_ }) | Select-Object -Last 1) -join ''
    $results += [pscustomobject]@{
      name = $tcName; status = $(if ($code -eq 0) { 'passed' } else { 'failed' }); detail = $tail; seconds = [Math]::Round($sw.Elapsed.TotalSeconds, 1)
    }
  }
  return $results
}

function Save-TestResults([string]$Root, $Results, [string]$Source) {
  # plain text date (ISO strings would be turned into DateTime objects by ConvertFrom-Json in PowerShell 7)
  $obj = [ordered]@{ recorded_utc = (Get-Date).ToUniversalTime().ToString('yyyy-MM-dd HH:mm') + ' UTC'; source = $Source; results = @($Results) }
  Write-Utf8File (Join-Path $Root '.transfer/test-results.json') ($obj | ConvertTo-Json -Depth 6)
}

function Get-TestResults([string]$Root) {
  $t = Read-Utf8File (Join-Path $Root '.transfer/test-results.json')
  if (-not $t) { return $null }
  return ($t | ConvertFrom-Json)
}

# ---------------------------------------------------------------------------------------------------------------
# managed documents. Text between <!-- AUTO:BEGIN x --> and <!-- AUTO:END x --> is regenerated; the rest is kept.
function Set-AutoBlock([string]$Text, [string]$Name, [string]$Content) {
  $begin = "<!-- AUTO:BEGIN $Name -->"; $end = "<!-- AUTO:END $Name -->"
  $block = "$begin`n$($Content.TrimEnd())`n$end"
  $rx = [regex]::Escape($begin) + '[\s\S]*?' + [regex]::Escape($end)
  if ($Text -match $rx) { return [regex]::Replace($Text, $rx, [Text.RegularExpressions.MatchEvaluator] { param($m) $block }) }
  return ($Text.TrimEnd() + "`n`n$block`n")
}

function Get-KitTemplate([string]$Name) {
  $p = Join-Path $PSScriptRoot "templates/$Name"
  return (Read-Utf8File $p)
}

function Expand-Template([string]$Text, $Config) {
  return $Text.Replace('{{PROJECT}}', $Config.project).Replace('{{REPOSITORY}}', $Config.repository).Replace('{{SLUG}}', $Config.slug).Replace('{{OWNER_LANGUAGE}}', $Config.owner_language).Replace('{{DEFAULT_BRANCH}}', $Config.default_branch)
}

function Update-ProjectDocs([string]$Root, $Config, [string]$Note) {
  $now = (Get-Date).ToUniversalTime().ToString('yyyy-MM-dd HH:mm') + ' UTC'
  $ver = Get-ProjectVersion $Root $Config
  $git = Get-GitFacts $Root
  $tasks = Get-Tasks $Root
  $tests = Get-TestResults $Root

  # create missing managed documents from the templates (existing files are never overwritten)
  foreach ($doc in @('HANDOVER.md', 'TASKS.md', 'CHATGPT.md', 'PROJECT_STATUS.md')) {
    $p = Join-Path $Root $doc
    if (-not (Test-Path -LiteralPath $p)) { Write-Utf8File $p (Expand-Template (Get-KitTemplate $doc) $Config) }
  }

  # PROJECT_REQUIREMENTS.md: generated verbatim from the configured sources
  $req = "# Project requirements - $($Config.project)`n`n" +
  "_Generated by the transfer kit from: $((@($Config.requirements_sources) -join ', ')). Do not edit this file; edit the sources._`n"
  foreach ($s in @($Config.requirements_sources)) {
    $t = Read-Utf8File (Join-Path $Root $s)
    if ($t) { $req += "`n---`n`n<!-- source: $s -->`n`n" + $t.TrimEnd() + "`n" }
  }
  Write-Utf8File (Join-Path $Root 'PROJECT_REQUIREMENTS.md') $req

  # status snapshot (shared by several documents)
  $testLines = @()
  if ($tests) {
    $testLines += "Recorded $($tests.recorded_utc) ($($tests.source)):"
    foreach ($r in @($tests.results)) { $testLines += "- **$($r.name)**: $($r.status)$(if ($r.detail) { " - $($r.detail)" })" }
  } else { $testLines += '- No test results recorded yet.' }
  $dirtyLine = if (@($git.Dirty).Count -gt 0) { "$(@($git.Dirty).Count) uncommitted change(s) (unfinished work is included in exports)" } else { 'clean' }
  $snapshot = @(
    "| Item | Value |", "|---|---|",
    "| Project | $($Config.project) |",
    "| Version | $ver |",
    "| Branch / commit | ``$($git.Branch)`` / ``$(if ($git.Commit.Length -ge 12) { $git.Commit.Substring(0, 12) } else { $git.Commit })`` |",
    "| Working tree | $dirtyLine |",
    "| Open tasks | $(@($tasks.Open).Count) (done: $(@($tasks.Done).Count)) |",
    "| Updated | $now$(if ($Note) { " - $Note" }) |"
  ) -join "`n"

  $statusPath = Join-Path $Root 'PROJECT_STATUS.md'
  $st = Read-Utf8File $statusPath
  $st = Set-AutoBlock $st 'snapshot' $snapshot
  $st = Set-AutoBlock $st 'tests' (($testLines) -join "`n")
  $st = Set-AutoBlock $st 'commits' ((@('```') + @($git.Log) + @('```')) -join "`n")
  Write-Utf8File $statusPath $st

  $hoPath = Join-Path $Root 'HANDOVER.md'
  $ho = Read-Utf8File $hoPath
  $topTasks = @($tasks.Open | Select-Object -First 12 | ForEach-Object { "- [ ] $_" })
  if ($topTasks.Count -eq 0) { $topTasks = @('- (no open tasks)') }
  $ho = Set-AutoBlock $ho 'snapshot' ($snapshot + "`n`n**Open tasks (from TASKS.md):**`n" + ($topTasks -join "`n") + "`n`n**Tests:**`n" + ($testLines -join "`n"))
  Write-Utf8File $hoPath $ho

  $tkPath = Join-Path $Root 'TASKS.md'
  $tk = Read-Utf8File $tkPath
  $tk = Set-AutoBlock $tk 'summary' "Open: $(@($tasks.Open).Count) | Done: $(@($tasks.Done).Count) | Updated: $now"
  Write-Utf8File $tkPath $tk

  foreach ($doc in @('CHATGPT.md', 'CLAUDE.md')) {
    $p = Join-Path $Root $doc
    $t = Read-Utf8File $p
    if ($null -eq $t) { continue }
    $t = Set-AutoBlock $t 'transfer-protocol' (Expand-Template (Get-KitTemplate 'PROTOCOL.md') $Config)
    $t = Set-AutoBlock $t 'project-facts' ("Project: $($Config.project) | Version: $ver | Branch: ``$($git.Branch)`` | Open tasks: $(@($tasks.Open).Count) | Updated: $now")
    Write-Utf8File $p $t
  }
  return [pscustomobject]@{ Version = $ver; Git = $git; Tasks = $tasks; Tests = $tests }
}

# ---------------------------------------------------------------------------------------------------------------
# zip (forward-slash entry names on every OS; Compress-Archive in 5.1 writes backslashes)
function New-ZipFromFiles([string]$ZipPath, [string]$Root, [string[]]$Rels, [hashtable]$ExtraTexts) {
  Add-Type -AssemblyName System.IO.Compression
  Add-Type -AssemblyName System.IO.Compression.FileSystem
  if (Test-Path -LiteralPath $ZipPath) { Remove-Item -LiteralPath $ZipPath -Force }
  $dir = Split-Path -Parent $ZipPath
  if ($dir -and -not (Test-Path -LiteralPath $dir)) { New-Item -ItemType Directory -Force -Path $dir | Out-Null }
  $fs = [IO.File]::Open($ZipPath, [IO.FileMode]::CreateNew)
  $zip = New-Object IO.Compression.ZipArchive($fs, [IO.Compression.ZipArchiveMode]::Create)
  try {
    foreach ($rel in $Rels) {
      [void][IO.Compression.ZipFileExtensions]::CreateEntryFromFile($zip, (Join-Path $Root $rel), $rel, [IO.Compression.CompressionLevel]::Optimal)
    }
    foreach ($k in $ExtraTexts.Keys) {
      $e = $zip.CreateEntry($k)
      $w = New-Object IO.StreamWriter($e.Open(), (New-Object Text.UTF8Encoding($false)))
      try { $w.Write($ExtraTexts[$k]) } finally { $w.Dispose() }
    }
  } finally { $zip.Dispose(); $fs.Dispose() }
}

function Expand-ZipSafely([string]$ZipPath, [string]$Dest) {
  Add-Type -AssemblyName System.IO.Compression
  Add-Type -AssemblyName System.IO.Compression.FileSystem
  $problems = @()
  $zip = [IO.Compression.ZipFile]::OpenRead($ZipPath)
  try {
    $destFull = [IO.Path]::GetFullPath($Dest)
    foreach ($e in $zip.Entries) {
      $name = $e.FullName -replace '\\', '/'
      if ($name.EndsWith('/')) { continue }
      if ($name -match '(^|/)\.\.(/|$)' -or $name.StartsWith('/') -or $name -match '^[A-Za-z]:') { $problems += "unsafe path: $name"; continue }
      if ($e.Length -gt 50MB) { $problems += "too large: $name"; continue }
      $target = [IO.Path]::GetFullPath((Join-Path $destFull $name))
      if (-not $target.StartsWith($destFull, [StringComparison]::OrdinalIgnoreCase)) { $problems += "unsafe path: $name"; continue }
      $d = Split-Path -Parent $target
      if (-not (Test-Path -LiteralPath $d)) { New-Item -ItemType Directory -Force -Path $d | Out-Null }
      [IO.Compression.ZipFileExtensions]::ExtractToFile($e, $target, $true)
    }
  } finally { $zip.Dispose() }
  return $problems
}

Export-ModuleMember -Function * -Variable KitVersion
