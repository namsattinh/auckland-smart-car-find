<#
  Self-contained tests for the Dual AI Project Transfer kit (no Pester needed).
  Runs on Windows PowerShell 5.1 and PowerShell 7+. Uses throw-away git repositories in the temp folder.
  Exit code 0 = all passed.
#>
$ErrorActionPreference = 'Stop'
$kit = Split-Path -Parent $PSScriptRoot
Import-Module (Join-Path $kit 'TransferKit.psm1') -Force -DisableNameChecking
$exe = (Get-Process -Id $PID).Path
$script:fails = 0; $script:passes = 0

function Check([bool]$Cond, [string]$What) {
  if ($Cond) { $script:passes++; Write-Host "  ok   $What" } else { $script:fails++; Write-Host "  FAIL $What" -ForegroundColor Red }
}
function Run-Kit([string]$Script, [string[]]$KitArgs) {
  $old = $ErrorActionPreference; $ErrorActionPreference = 'Continue'
  try { $out = & $exe -NoProfile -ExecutionPolicy Bypass -File (Join-Path $kit $Script) @KitArgs 2>&1 } finally { $ErrorActionPreference = $old }
  return [pscustomobject]@{ Code = $LASTEXITCODE; Out = (@($out | ForEach-Object { "$_" }) -join "`n") }
}
function G([string]$Repo, [string[]]$A) { (Invoke-Git $Repo $A -AllowFail).Out }
function New-TestZip([string]$Path, [hashtable]$Entries) {
  Add-Type -AssemblyName System.IO.Compression
  if (Test-Path -LiteralPath $Path) { Remove-Item -LiteralPath $Path -Force }
  $fs = [IO.File]::Open($Path, [IO.FileMode]::CreateNew)
  $zip = New-Object IO.Compression.ZipArchive($fs, [IO.Compression.ZipArchiveMode]::Create)
  try {
    foreach ($k in $Entries.Keys) {
      $w = New-Object IO.StreamWriter($zip.CreateEntry($k).Open(), (New-Object Text.UTF8Encoding($false)))
      try { $w.Write($Entries[$k]) } finally { $w.Dispose() }
    }
  } finally { $zip.Dispose(); $fs.Dispose() }
}
function Get-ZipNames([string]$Path) {
  Add-Type -AssemblyName System.IO.Compression.FileSystem
  $z = [IO.Compression.ZipFile]::OpenRead($Path)
  try { return @($z.Entries | ForEach-Object { $_.FullName }) } finally { $z.Dispose() }
}
function Read-ZipText([string]$Path, [string]$Name) {
  Add-Type -AssemblyName System.IO.Compression.FileSystem
  $z = [IO.Compression.ZipFile]::OpenRead($Path)
  try { $r = New-Object IO.StreamReader($z.GetEntry($Name).Open()); try { return $r.ReadToEnd() } finally { $r.Dispose() } } finally { $z.Dispose() }
}
function Sha([string]$Text) { Get-BytesSha256 ((New-Object Text.UTF8Encoding($false)).GetBytes($Text)) }
function Branch([string]$Repo) { (G $Repo @('rev-parse', '--abbrev-ref', 'HEAD')) | Select-Object -First 1 }

$base = Join-Path ([IO.Path]::GetTempPath()) ("transfer-test-" + [guid]::NewGuid().ToString('N').Substring(0, 8))
$repo = Join-Path $base 'proj'
$out = Join-Path $base 'out'
New-Item -ItemType Directory -Force -Path $repo, $out | Out-Null
try {
  Write-Host "Kit tests in $base ($($PSVersionTable.PSEdition) $($PSVersionTable.PSVersion))"
  # ---- a small project with things that must never leave the machine ------------------------------------------
  $fakeKey = '-----BEGIN ' + 'OPENSSH PRIVATE KEY-----' + "`nAAAA`n-----END OPENSSH PRIVATE KEY-----`n"
  $files = @{
    'app.py' = "print('v1')`n"; 'REQ.md' = "# Requirements`n- must work`n"; '.env' = "TOKEN=abc`n"; '.env.example' = "TOKEN=`n";
    'id_rsa' = $fakeKey; 'notes/leaked.txt' = "oops $fakeKey"; 'node_modules/x/index.js' = "x`n"; 'data.db' = "SQLite`n";
    '.github/workflows/ci.yml' = "name: CI`n"; 'CLAUDE.md' = "# CLAUDE.md`nKeep this line.`n"; 'VERSION' = "1.2.3`n"
  }
  foreach ($k in $files.Keys) { Write-Utf8File (Join-Path $repo $k) $files[$k] }
  $cfg = [ordered]@{
    project = 'Demo Project'; slug = 'demo'; repository = 'owner/demo'; default_branch = 'main'
    requirements_sources = @('REQ.md'); version_files = @(@{ path = 'VERSION'; pattern = '^\s*(\S+)' })
    test_commands = @(@{ name = 'unit'; cwd = '.'; unix = "! grep -q FAIL app.py"; windows = 'findstr /c:"FAIL" app.py >nul && exit 1 || exit 0'; requires = @() })
    protected_paths = @('.github/workflows/'); exclude = @(); keep = @(); max_file_kb = 512
  }
  Write-Utf8File (Join-Path $repo 'transfer.config.json') ($cfg | ConvertTo-Json -Depth 5)
  Write-Utf8File (Join-Path $repo '.gitignore') ".transfer/`ntransfer-out/`n"
  G $repo @('init', '-q', '-b', 'main') | Out-Null
  G $repo @('config', 'user.email', 't@example.com') | Out-Null; G $repo @('config', 'user.name', 'Test') | Out-Null
  G $repo @('config', 'commit.gpgsign', 'false') | Out-Null
  G $repo @('add', '-A') | Out-Null; G $repo @('commit', '-q', '-m', 'init') | Out-Null
  # unfinished work: a modified and an untracked file must be in the export
  Write-Utf8File (Join-Path $repo 'app.py') "print('v1 + unfinished')`n"
  Write-Utf8File (Join-Path $repo 'wip_new.py') "x = 1`n"

  Write-Host 'Kit scripts are ASCII (Windows PowerShell 5.1 reads BOM-less scripts as ANSI)'
  foreach ($f in @(Get-ChildItem -LiteralPath $kit -Recurse -File | Where-Object { $_.Extension -in @(".ps1", ".psm1") })) {
    $nonAscii = @([IO.File]::ReadAllBytes($f.FullName) | Where-Object { $_ -gt 127 }).Count
    Check ($nonAscii -eq 0) "$($f.Name) is ASCII"
  }
  Write-Host 'Export'
  $zipPath = Join-Path $out 'PROJECT_TRANSFER.zip'
  $r = Run-Kit 'Export-Project.ps1' @('-Root', $repo, '-OutFile', $zipPath, '-RunTests')
  Check ($r.Code -eq 0) "export succeeds ($($r.Code)) $(if ($r.Code) { $r.Out })"
  $names = Get-ZipNames $zipPath
  foreach ($n in @('app.py', 'wip_new.py', 'REQ.md', '.env.example', 'TRANSFER_MANIFEST.json', 'TEST_RESULTS.json', 'HANDOVER.md', 'TASKS.md', 'PROJECT_STATUS.md', 'PROJECT_REQUIREMENTS.md', 'CHATGPT.md', 'CLAUDE.md')) {
    Check ($names -contains $n) "package contains $n"
  }
  foreach ($n in @('.env', 'id_rsa', 'notes/leaked.txt', 'node_modules/x/index.js', 'data.db')) { Check (-not ($names -contains $n)) "package excludes $n" }
  $man = (Read-ZipText $zipPath 'TRANSFER_MANIFEST.json') | ConvertFrom-Json
  Check ($man.version -eq '1.2.3') 'manifest has the version'
  Check (@($man.excluded | Where-Object { $_.path -eq 'notes/leaked.txt' }).Count -eq 1) 'secret file is reported as excluded'
  Check ((Read-ZipText $zipPath 'app.py') -match 'unfinished') 'unfinished (uncommitted) work is exported'
  Check ((Read-ZipText $zipPath 'PROJECT_REQUIREMENTS.md') -match 'must work') 'requirements are generated from the sources'
  Check ((Read-ZipText $zipPath 'TEST_RESULTS.json') -match 'passed') 'test results are included'
  Check ((Read-Utf8File (Join-Path $repo 'CLAUDE.md')) -match 'Keep this line' -and (Read-Utf8File (Join-Path $repo 'CLAUDE.md')) -match 'AUTO:BEGIN transfer-protocol') 'CLAUDE.md keeps its text and gains the protocol block'
  $appHash = ($man.files | Where-Object { $_.path -eq 'app.py' }).sha256
  $wipHash = ($man.files | Where-Object { $_.path -eq 'wip_new.py' }).sha256
  G $repo @('add', '-A') | Out-Null; G $repo @('commit', '-q', '-m', 'save unfinished work + docs') | Out-Null

  Write-Host 'Import (valid update)'
  $upd = Join-Path $out 'CHATGPT_UPDATE.zip'
  $u = [ordered]@{ format = 'chatgpt-update/1'; base_commit = $man.base_commit; summary = 'v2 and a helper'
    files = @(
      @{ path = 'app.py'; action = 'modify'; base_sha256 = $appHash },
      @{ path = 'src/helper.py'; action = 'add' },
      @{ path = 'wip_new.py'; action = 'delete'; base_sha256 = $wipHash },
      @{ path = 'TASKS.md'; action = 'modify' }) }
  New-TestZip $upd @{ 'CHATGPT_UPDATE.json' = ($u | ConvertTo-Json -Depth 5); 'files/app.py' = "print('v2')`n"; 'files/src/helper.py' = "def h():`n    return 1`n"; 'files/TASKS.md' = "# TASKS`n- [ ] next thing`n- [x] v2`n" }
  Write-Utf8File (Join-Path $repo 'owner_scratch.txt') "private note`n"   # an untracked file of the owner
  $r = Run-Kit 'Import-Project.ps1' @('-Root', $repo, '-Package', $upd, '-Stay')
  Check ($r.Code -eq 0) "valid import succeeds ($($r.Code)) $(if ($r.Code) { $r.Out })"
  $br = Branch $repo
  Check ($br -like 'chatgpt/import-*') "import is on its own branch ($br)"
  Check ((Read-Utf8File (Join-Path $repo 'app.py')) -match 'v2') 'modified file applied'
  Check (Test-Path -LiteralPath (Join-Path $repo 'src/helper.py')) 'added file applied'
  Check (-not (Test-Path -LiteralPath (Join-Path $repo 'wip_new.py'))) 'deleted file removed'
  Check ((G $repo @('show', 'main:app.py')) -join '' -match 'unfinished') 'main is untouched'
  Check (-not ((G $repo @('ls-tree', '-r', '--name-only', 'HEAD')) -contains 'owner_scratch.txt')) 'owner''s untracked files are not committed by an import'
  Check (Test-Path -LiteralPath (Join-Path $repo 'owner_scratch.txt')) 'owner''s untracked file is still there'
  $id = ($r.Out | Select-String -Pattern 'IMPORT OK \(id (\S+)\)').Matches[0].Groups[1].Value

  Write-Host 'Rollback of an import'
  $r = Run-Kit 'Import-Project.ps1' @('-Root', $repo, '-Rollback', $id)
  Check ($r.Code -eq 0) 'rollback succeeds'
  Check ((Branch $repo) -eq 'main') 'back on main'
  Check (-not ((G $repo @('branch', '--list', 'chatgpt/*')) -join '')) 'import branch deleted'

  Write-Host 'Conflict detection'
  Write-Utf8File (Join-Path $repo 'app.py') "print('changed on GitHub meanwhile')`n"
  G $repo @('commit', '-q', '-am', 'concurrent change') | Out-Null
  $headBefore = (G $repo @('rev-parse', 'HEAD')) | Select-Object -First 1
  $r = Run-Kit 'Import-Project.ps1' @('-Root', $repo, '-Package', $upd)
  Check ($r.Code -eq 2 -and $r.Out -match 'conflict') 'conflicting import is rejected'
  Check (((G $repo @('rev-parse', 'HEAD')) | Select-Object -First 1) -eq $headBefore -and (Branch $repo) -eq 'main') 'repository unchanged after a conflict'

  Write-Host 'Failing tests roll back'
  $cur = Sha ((Read-Utf8File (Join-Path $repo 'app.py')))
  $bad = Join-Path $out 'bad.zip'
  New-TestZip $bad @{ 'CHATGPT_UPDATE.json' = (@{ format = 'chatgpt-update/1'; base_commit = $headBefore; files = @(@{ path = 'app.py'; action = 'modify'; base_sha256 = $cur }, @{ path = 'src/new_module.py'; action = 'add' }) } | ConvertTo-Json -Depth 5); 'files/app.py' = "print('FAIL')`n"; 'files/src/new_module.py' = "y = 2`n" }
  $r = Run-Kit 'Import-Project.ps1' @('-Root', $repo, '-Package', $bad)
  Check ($r.Code -eq 2 -and $r.Out -match 'tests failed') 'import with failing tests is rejected'
  Check ((Branch $repo) -eq 'main' -and (Read-Utf8File (Join-Path $repo 'app.py')) -match 'meanwhile') 'files restored after failed tests'
  Check (-not (Test-Path -LiteralPath (Join-Path $repo 'src/new_module.py'))) 'files added by the failed import are removed'
  Check (-not ((G $repo @('branch', '--list', 'chatgpt/*')) -join '')) 'failed import branch deleted'

  Write-Host 'Validation'
  $p = Join-Path $out 'prot.zip'
  New-TestZip $p @{ 'CHATGPT_UPDATE.json' = (@{ base_commit = $headBefore; files = @(@{ path = '.github/workflows/ci.yml'; action = 'modify' }) } | ConvertTo-Json -Depth 5); 'files/.github/workflows/ci.yml' = "name: hacked`n" }
  $r = Run-Kit 'Import-Project.ps1' @('-Root', $repo, '-Package', $p)
  Check ($r.Code -eq 2 -and $r.Out -match 'protected path') 'protected path refused'
  $s = Join-Path $out 'secret.zip'
  New-TestZip $s @{ 'CHATGPT_UPDATE.json' = (@{ base_commit = $headBefore; files = @(@{ path = 'cfg.py'; action = 'add' }) } | ConvertTo-Json -Depth 5); 'files/cfg.py' = ("T = 'ghp_" + ('a' * 36) + "'`n") }
  $r = Run-Kit 'Import-Project.ps1' @('-Root', $repo, '-Package', $s)
  Check ($r.Code -eq 2 -and $r.Out -match 'GitHub token') 'secret in an update refused'
  $e = Join-Path $out 'env.zip'
  New-TestZip $e @{ 'CHATGPT_UPDATE.json' = (@{ base_commit = $headBefore; files = @(@{ path = '.env'; action = 'add' }) } | ConvertTo-Json -Depth 5); 'files/.env' = "A=1`n" }
  $r = Run-Kit 'Import-Project.ps1' @('-Root', $repo, '-Package', $e)
  Check ($r.Code -eq 2 -and $r.Out -match 'excluded file type') '.env in an update refused'
  $t = Join-Path $out 'trav.zip'
  New-TestZip $t @{ 'CHATGPT_UPDATE.json' = '{"files": []}'; 'files/../../evil.txt' = 'x' }
  $r = Run-Kit 'Import-Project.ps1' @('-Root', $repo, '-Package', $t)
  Check ($r.Code -eq 2 -and $r.Out -match 'unsafe path') 'path traversal refused'
  Check (-not (Test-Path -LiteralPath (Join-Path $base 'evil.txt'))) 'nothing written outside the project'
  $j = Join-Path $out 'json.zip'
  New-TestZip $j @{ 'CHATGPT_UPDATE.json' = (@{ base_commit = $headBefore; files = @(@{ path = 'conf.json'; action = 'add' }) } | ConvertTo-Json -Depth 5); 'files/conf.json' = '{ broken' }
  $r = Run-Kit 'Import-Project.ps1' @('-Root', $repo, '-Package', $j)
  Check ($r.Code -eq 2 -and $r.Out -match 'invalid JSON') 'invalid JSON refused'
  $d = Join-Path $out 'dry.zip'
  New-TestZip $d @{ 'CHATGPT_UPDATE.json' = (@{ base_commit = $headBefore; files = @(@{ path = 'src/dry.py'; action = 'add' }) } | ConvertTo-Json -Depth 5); 'files/src/dry.py' = "z = 3`n" }
  $r = Run-Kit 'Import-Project.ps1' @('-Root', $repo, '-Package', $d, '-DryRun')
  Check ($r.Code -eq 0 -and -not (Test-Path -LiteralPath (Join-Path $repo 'src/dry.py'))) 'dry run changes nothing'

  Write-Host 'Full-tree package (ChatGPT returned the whole project)'
  G $repo @('reset', '-q', '--hard') | Out-Null
  $r = Run-Kit 'Export-Project.ps1' @('-Root', $repo, '-OutFile', $zipPath)
  G $repo @('add', '-A') | Out-Null; G $repo @('commit', '-q', '-m', 'docs') | Out-Null
  $tree = Join-Path $out 'tree'; Remove-Item -LiteralPath $tree -Recurse -Force -ErrorAction SilentlyContinue
  New-Item -ItemType Directory -Force -Path $tree | Out-Null
  Expand-ZipSafely $zipPath $tree | Out-Null
  Write-Utf8File (Join-Path $tree 'src/from_tree.py') "w = 4`n"
  Write-Utf8File (Join-Path $tree 'REQ.md') "# Requirements`n- must work`n- and more`n"
  $treeZip = Join-Path $out 'tree.zip'
  $rels = @(Get-ChildItem -LiteralPath $tree -Recurse -File | ForEach-Object { ConvertTo-RelPath $tree $_.FullName })
  New-ZipFromFiles $treeZip $tree $rels @{}
  $r = Run-Kit 'Import-Project.ps1' @('-Root', $repo, '-Package', $treeZip, '-Stay')
  Check ($r.Code -eq 0) "full-tree import succeeds $(if ($r.Code) { $r.Out })"
  Check ((Test-Path -LiteralPath (Join-Path $repo 'src/from_tree.py')) -and (Read-Utf8File (Join-Path $repo 'REQ.md')) -match 'and more') 'only changed/new files applied'
  G $repo @('switch', '-q', 'main') | Out-Null

  Write-Host 'Save-Progress'
  Write-Utf8File (Join-Path $repo 'half.py') "todo = True`n"
  $r = Run-Kit 'Save-Progress.ps1' @('-Root', $repo, '-Message', 'half done', '-Unfinished', '-NoPush')
  Check ($r.Code -eq 0 -and (Branch $repo) -like 'wip/*') "unfinished work saved on a wip/ branch ($(Branch $repo))"
  Check (-not ((G $repo @('ls-tree', '-r', '--name-only', 'main')) -contains 'half.py')) 'main does not receive unfinished work'
  G $repo @('switch', '-q', 'main') | Out-Null
  Write-Utf8File (Join-Path $repo 'creds.txt') $fakeKey
  $r = Run-Kit 'Save-Progress.ps1' @('-Root', $repo, '-Message', 'should refuse', '-NoPush')
  Check ($r.Code -ne 0 -and $r.Out -match 'secrets found') 'Save-Progress refuses secrets'
  Remove-Item -LiteralPath (Join-Path $repo 'creds.txt') -Force

  Write-Host 'Install into another project'
  $other = Join-Path $base 'other'
  New-Item -ItemType Directory -Force -Path $other | Out-Null
  Write-Utf8File (Join-Path $other 'CLAUDE.md') "# Other project`nExisting rule.`n"
  Write-Utf8File (Join-Path $other 'pyproject.toml') "[project]`nname='o'`nversion = `"0.9.0`"`n"
  G $other @('init', '-q', '-b', 'master') | Out-Null
  $r = Run-Kit 'Install-Transfer.ps1' @('-Target', $other, '-Project', 'Other', '-Repository', 'owner/other')
  Check ($r.Code -eq 0) "install succeeds $(if ($r.Code) { $r.Out })"
  foreach ($f in @('tools/transfer/Export-Project.ps1', 'tools/transfer/Import-Project.ps1', 'tools/transfer/templates/PROTOCOL.md', 'transfer.config.json', '.github/workflows/transfer.yml', 'HANDOVER.md', 'TASKS.md', 'CHATGPT.md', 'PROJECT_STATUS.md', 'PROJECT_REQUIREMENTS.md')) {
    Check (Test-Path -LiteralPath (Join-Path $other $f)) "installed $f"
  }
  $oc = Read-Utf8File (Join-Path $other 'CLAUDE.md')
  Check ($oc -match 'Existing rule' -and $oc -match 'RESUME PROJECT') 'existing CLAUDE.md kept and extended'
  $ocfg = (Read-Utf8File (Join-Path $other 'transfer.config.json')) | ConvertFrom-Json
  Check ($ocfg.default_branch -eq 'master' -and @($ocfg.version_files).Count -ge 1) 'config detects default branch and version file'
  Check ((Read-Utf8File (Join-Path $other '.github/workflows/transfer.yml')) -match 'branches: \[master\]') 'workflow uses the default branch'
} finally {
  Remove-Item -LiteralPath $base -Recurse -Force -ErrorAction SilentlyContinue
}
Write-Host ""
Write-Host "Kit tests: $script:passes passed, $script:fails failed"
if ($script:fails) { exit 1 } else { exit 0 }
