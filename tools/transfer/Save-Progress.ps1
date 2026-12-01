<#
.SYNOPSIS
  Milestone checkpoint: refreshes the managed documents (status, handover snapshot, task summary), refuses secrets,
  commits everything (including unfinished work) and pushes it to GitHub.
  Unfinished or untested work never lands on the default branch: it goes to a wip/<date>-<topic> branch, which CI
  checks but never deploys.
.EXAMPLE
  pwsh tools/transfer/Save-Progress.ps1 -Message "filters: engine size done"            # finished milestone
.EXAMPLE
  pwsh tools/transfer/Save-Progress.ps1 -Message "language switch half done" -Unfinished
#>
[CmdletBinding()]
param(
  [Parameter(Mandatory = $true)][string]$Message,
  [string]$Root,
  [switch]$Unfinished,   # work is not complete/tested: save it on a wip/ branch
  [switch]$RunTests,     # run the project tests and record the results first (failures also route to wip/)
  [switch]$NoPush
)
$ErrorActionPreference = 'Stop'
Import-Module (Join-Path $PSScriptRoot 'TransferKit.psm1') -Force -DisableNameChecking
if (-not $Root) { $Root = (Resolve-Path (Join-Path $PSScriptRoot '../..')).Path }
$Root = (Resolve-Path -LiteralPath $Root).Path
$cfg = Get-TransferConfig $Root
if (-not (Test-GitRepo $Root)) { throw 'Save-Progress needs a git repository (GitHub is the source of truth).' }

if ($RunTests) {
  $res = @(Invoke-ProjectTests $Root $cfg)
  Save-TestResults $Root $res 'save-progress'
  foreach ($r in $res) { Write-Host ("  {0}: {1} {2}" -f $r.name, $r.status, $r.detail) }
  if (@($res | Where-Object { $_.status -eq 'failed' }).Count) { Write-Warning 'tests failed: saving as unfinished work'; $Unfinished = $true }
}
Update-ProjectDocs $Root $cfg "checkpoint: $Message" | Out-Null

# never commit secrets or excluded files
Invoke-Git $Root @('add', '-A', '--', '.') | Out-Null
$staged = @((Invoke-Git $Root @('-c', 'core.quotepath=off', 'diff', '--cached', '--name-only', '--diff-filter=ACMR')).Out | Where-Object { $_ })
$blocked = @()
foreach ($s in $staged) {
  if (Test-Excluded $s $cfg) { Invoke-Git $Root @('reset', '-q', '--', $s) | Out-Null; Write-Warning "not committed (excluded type): $s"; continue }
  $full = Join-Path $Root $s
  if (Test-Path -LiteralPath $full -PathType Leaf) {
    $bytes = [IO.File]::ReadAllBytes($full)
    if (-not (Test-BinaryBytes $bytes)) {
      $hits = @(Find-Secrets ([Text.Encoding]::UTF8.GetString($bytes)) | Where-Object { $_.Level -eq 'block' })
      if ($hits.Count) { $blocked += "$s ($($hits[0].Rule))" }
    }
  }
}
if ($blocked.Count) {
  Invoke-Git $Root @('reset', '-q') | Out-Null
  throw ("Refusing to save: secrets found in " + ($blocked -join ', ') + '. Remove them and try again.')
}
if (-not @((Invoke-Git $Root @('diff', '--cached', '--name-only')).Out | Where-Object { $_ }).Count) {
  Write-Host 'Nothing new to save (documents already current).'
  exit 0
}

$branch = ((Invoke-Git $Root @('rev-parse', '--abbrev-ref', 'HEAD')).Out | Select-Object -First 1)
if ($Unfinished -and $branch -eq $cfg.default_branch) {
  $topic = ($Message.ToLowerInvariant() -replace '[^a-z0-9]+', '-').Trim('-')
  if ($topic.Length -gt 40) { $topic = $topic.Substring(0, 40).Trim('-') }
  $branch = "wip/$((Get-Date).ToString('yyyyMMdd-HHmm'))-$topic"
  Invoke-Git $Root @('switch', '-q', '-c', $branch) | Out-Null
  Write-Host "Unfinished work goes to $branch (the default branch is not touched)."
}
$prefix = if ($Unfinished) { 'WIP checkpoint' } else { 'Checkpoint' }
Invoke-Git $Root @('commit', '-q', '-m', "${prefix}: $Message") | Out-Null
$sha = ((Invoke-Git $Root @('rev-parse', '--short', 'HEAD')).Out | Select-Object -First 1)
if (-not $NoPush) {
  $ok = $false
  foreach ($i in 1..4) {
    $p = Invoke-Git $Root @('push', '-q', '-u', 'origin', $branch) -AllowFail
    if ($p.Code -eq 0) { $ok = $true; break }
    Start-Sleep -Seconds ([Math]::Pow(2, $i))
  }
  if (-not $ok) { Write-Warning "push failed; the checkpoint is committed locally ($sha on $branch)" } else { Write-Host "Saved and pushed $sha on $branch." }
} else { Write-Host "Saved $sha on $branch (not pushed)." }
