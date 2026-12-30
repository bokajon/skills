<#
Run Codex CLI once to paint one image from a prompt file. Finds codex.exe itself.
  powershell -NoProfile -ExecutionPolicy Bypass -File codex_run.ps1 -Prompt <prompt.md> -OutDir <folder> -Expect <png path> `
     [-Model <slug> -Effort <level>] [-CheckOnly] [-Style a.webp,b.webp] [-TimeoutSec 900] [-NoWait]
Foreground by default: returns when the PNG exists and the process ended (exit 0), or exit 2 = process ended
without the PNG, 3 = the PNG already exists (nothing is overwritten), 4 = timeout, 5 = no codex found. Exit 6 = unsupported or unverified model/effort.
-NoWait starts the process and returns at once (prints PID and log paths); poll with
  Test-Path <png> and Get-Process -Id <pid>.
Search order: codex on PATH, npm global, Store app (copy of codex.exe plus its four helper exes next to each
other into a scratch folder, because the Store folder itself cannot be run from).
#>
param(
  [Parameter(Mandatory)][string]$Prompt,
  [Parameter(Mandatory)][string]$OutDir,
  [Parameter(Mandatory)][string]$Expect,
  [string]$Model = '',
  [string]$Effort = '',
  [switch]$CheckOnly,
  [string[]]$Style = @(),
  [int]$TimeoutSec = 900,
  [switch]$NoWait,
  [string]$Scratch = (Join-Path $env:TEMP 'kiln-codex')
)
$ErrorActionPreference = 'Stop'
if (Test-Path -LiteralPath $Expect) { Write-Output "EXISTS $Expect"; exit 3 }
New-Item -ItemType Directory -Force -Path $OutDir | Out-Null

function Find-Codex {
  $c = Get-Command codex.exe -ErrorAction SilentlyContinue
  if ($c) { return $c.Source }
  $npm = Join-Path $env:APPDATA 'npm\codex.cmd'
  if (Test-Path $npm) { return $npm }
  $res = @()
  try { $res += Get-AppxPackage -Name 'OpenAI.Codex*' -ErrorAction Stop | ForEach-Object { Join-Path $_.InstallLocation 'app\resources' } } catch {}
  $res += Get-ChildItem (Join-Path $env:ProgramFiles 'WindowsApps') -Directory -Filter 'OpenAI.Codex_*' -ErrorAction SilentlyContinue |
    Sort-Object Name -Descending | ForEach-Object { Join-Path $_.FullName 'app\resources' }
  foreach ($r in $res) {
    if (Test-Path (Join-Path $r 'codex.exe')) {
      New-Item -ItemType Directory -Force -Path $Scratch | Out-Null
      foreach ($n in 'codex.exe','codex-code-mode-host.exe','codex-command-runner.exe','codex-windows-sandbox-setup.exe','rg.exe') {
        $src = Join-Path $r $n; $dst = Join-Path $Scratch $n
        if ((Test-Path $src) -and -not (Test-Path $dst)) { Copy-Item $src $dst }
      }
      return (Join-Path $Scratch 'codex.exe')
    }
  }
  return $null
}
$exe = Find-Codex
if (-not $exe) { Write-Output 'NO-CODEX'; exit 5 }

$a = @('exec')
if ($Model -or $Effort) {
  if (!$Model -or !$Effort) { Write-Output 'Specify both Model and Effort or neither.'; exit 6 }
  try {
    $raw = & $exe debug models | Out-String
    if ($LASTEXITCODE) { throw 'model catalog unavailable' }
    $catalog = $raw | ConvertFrom-Json
    $matchesFound = @($catalog.models | Where-Object { $_.slug -ceq $Model -and $_.visibility -eq 'list' })
    if ($matchesFound.Count -ne 1 -or $matchesFound[0].supported_reasoning_levels.effort -cnotcontains $Effort) {
      throw 'unsupported model or effort'
    }
  } catch { Write-Output "Cannot verify Codex settings: $_"; exit 6 }
  $a += @('-m',$Model,'-c',"model_reasoning_effort='$Effort'")
}
if ($CheckOnly) { Write-Output 'OK configuration (no generation)'; exit 0 }
$a += @('-s','workspace-write','-C',('"{0}"' -f $OutDir))
foreach ($s in $Style) { $a += @('-i',('"{0}"' -f $s)) }
$a += @('--skip-git-repo-check','-')
$stamp = Get-Date -Format 'yyyyMMdd-HHmmss'
$log = Join-Path $OutDir "codex-run-$stamp.log"; $err = Join-Path $OutDir "codex-run-$stamp.err"
$t0 = Get-Date
$p = Start-Process -FilePath $exe -ArgumentList $a -RedirectStandardInput $Prompt -RedirectStandardOutput $log -RedirectStandardError $err -WindowStyle Hidden -PassThru
Write-Output "PID $($p.Id) LOG $log ERR $err"
if ($NoWait) { exit 0 }
while (-not $p.HasExited) {
  if (((Get-Date) - $t0).TotalSeconds -gt $TimeoutSec) { Write-Output "TIMEOUT after $TimeoutSec s (process left running, PID $($p.Id))"; exit 4 }
  Start-Sleep -Seconds 3
}
$sec = [math]::Round(((Get-Date) - $t0).TotalSeconds, 1)
if ($p.ExitCode -eq 0 -and (Test-Path -LiteralPath $Expect)) { Write-Output "OK $Expect in $sec s (codex exit $($p.ExitCode))"; exit 0 }
Write-Output "CHECK-OUTPUT after $sec s (codex exit $($p.ExitCode)), see $log and $err"; exit 2
