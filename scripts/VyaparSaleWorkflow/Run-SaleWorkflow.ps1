<#
.SYNOPSIS
    Live run of VyaparSaleWorkflow against the Vyapar TEST company. Prepares a Sale draft and stops at
    READY_FOR_APPROVAL. It NEVER saves, prints, shares or sends.
.DESCRIPTION
    Preconditions: Vyapar on the Home screen (no form open), TEST company loaded, Scroll Lock OFF.
    EMERGENCY STOP: press Scroll Lock (or write STOP into the kill file). The workflow checks it before every action
    and every observation, stops issuing input and does NOT try to recover.
.EXAMPLE
    .\Run-SaleWorkflow.ps1 -Customer 'existing party' -Item 'Sample Item' -Quantity 2 -ExpectedRate 100
#>
[CmdletBinding()]
param(
    [Parameter(Mandatory = $true)][string]$Customer,
    [Parameter(Mandatory = $true)][string]$Item,
    [Parameter(Mandatory = $true)][double]$Quantity,
    [double]$ExpectedRate = -1,
    [string]$ExpectedFirm = '',
    [string]$KillFile,
    [switch]$NoKeyboardFallback,
    [switch]$NoVisual
)
$ErrorActionPreference = 'Stop'
$pkg = $PSScriptRoot
& (Join-Path $pkg 'safety\Test-WorkflowSafety.ps1') -PackageRoot $pkg | Out-Null
if ($LASTEXITCODE -ne 0) { Write-Host 'Aborting: workflow safety gate failed.' -ForegroundColor Red; exit 1 }
& (Join-Path (Split-Path -Parent $pkg) 'VyaparFieldLocatorV2\safety\Test-ReadOnlySafety.ps1') -PackageRoot (Join-Path (Split-Path -Parent $pkg) 'VyaparFieldLocatorV2') | Out-Null
if ($LASTEXITCODE -ne 0) { Write-Host 'Aborting: V2 safety gate failed.' -ForegroundColor Red; exit 1 }
. (Join-Path $pkg 'VyaparSaleWorkflow.ps1')
Add-Type -AssemblyName UIAutomationClient; Add-Type -AssemblyName UIAutomationTypes

$stamp = Get-Date -Format 'yyyyMMdd-HHmmss'
$out = Join-Path $pkg ('output\run-' + $stamp); New-Item -ItemType Directory -Force -Path $out | Out-Null
if (-not $KillFile) { $KillFile = Join-Path $pkg 'output\KILL.txt' }
if (-not (Test-Path -LiteralPath $KillFile)) { [System.IO.File]::WriteAllText($KillFile, '') }
$adapter = New-LiveAdapter -NoVisual:$NoVisual
$wf = New-SaleWorkflow -Adapter $adapter -Config @{ KillFile = $KillFile; AllowKeyboardFallback = (-not $NoKeyboardFallback); ExpectedFirm = $ExpectedFirm }
$k = Test-KillSwitch -Wf $wf
if ($k) { Write-Host ('Emergency stop is active before start: ' + $k + '. Turn it off and rerun.') -ForegroundColor Red; exit 2 }

$rate = $null; if ($ExpectedRate -ge 0) { $rate = $ExpectedRate }
$final = Invoke-SaleDraft -Wf $wf -Customer $Customer -Item $Item -Quantity $Quantity -ExpectedRate $rate -ExpectedFirm $ExpectedFirm

$report = [pscustomobject]@{ Tool = 'VyaparSaleWorkflow 1.0.0'; Started = $wf.Started; Finished = (Get-Date -Format 'yyyy-MM-dd HH:mm:ss'); FinalState = $final
    Request = [pscustomobject]@{ Customer = $Customer; Item = $Item; Quantity = $Quantity; ExpectedRate = $rate; ExpectedFirm = $ExpectedFirm }
    Results = $wf.Results; Transitions = $wf.Transitions; InputLog = $wf.InputLog; AdapterCalls = $adapter.Calls; UsedKeyboard = $wf.UsedKeyboard
    LastObservation = (Get-PersistableObservation $wf.LastObservation) }
$json = ConvertTo-MaskedJson -Object $report -MaskTerms @($wf.MaskTerms) -Depth 9
[System.IO.File]::WriteAllText((Join-Path $out 'result.json'), $json, (New-Object System.Text.UTF8Encoding($true)))
$lines = @('VyaparSaleWorkflow live run ' + $stamp, ('FINAL STATE: ' + $final), '')
foreach ($r in $wf.Results) { $lines += ('{0,-26} {1,-5} {2,-24} verified={3,-5} method={4} {5}' -f $r.operation, $r.success, $r.code, $r.verified, $r.method, $r.detail) }
$sum = ($lines -join "`r`n")
$i = 0; foreach ($t in @($wf.MaskTerms | Where-Object { $_ } | Sort-Object Length -Descending)) { $i++; $sum = [regex]::Replace($sum, [regex]::Escape($t), ('<masked:term' + $i + '>'), 'IgnoreCase') }
[System.IO.File]::WriteAllText((Join-Path $out 'summary.txt'), $sum, (New-Object System.Text.UTF8Encoding($true)))
Write-Host $sum
Write-Host ('Results: ' + $out)
if ($final -eq 'READY_FOR_APPROVAL') { exit 0 } else { exit 3 }
