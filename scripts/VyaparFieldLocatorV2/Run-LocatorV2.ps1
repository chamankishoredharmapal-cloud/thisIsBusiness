<#
.SYNOPSIS
    VyaparFieldLocatorV2 - READ-ONLY locator for Vyapar 37.1.0 forms:
    Sale, Purchase, Payment-In, Payment-Out, Expense, Add Party, Add Item, Stock Adjustment.

.DESCRIPTION
    Takes one snapshot of the visible Vyapar window (or analyses a saved tree / screenshot offline) and reports:
      which form is open, every expected control (status, type, AutomationId + reliability, UIA patterns, state,
      masked value), safety class / action policy, unclassified actionable controls, dialogs / menus / suggestion
      lists / coach-marks, unexpected windows, excluded helper processes, focus position, and a visual
      cross-check for dialogs that UI Automation does not expose.
    It never clicks, types, sets values, moves focus, expands, selects, saves, prints, imports or exports.

.EXAMPLE
    .\Run-LocatorV2.ps1 -Label sale-empty
.EXAMPLE
    .\Run-LocatorV2.ps1 -FromTreeJson ..\..\full-audit\ui-trees\91-purchase-form-empty\tree-masked.json
.EXAMPLE
    .\Run-LocatorV2.ps1 -FromTreeJson <tree.json> -FromImage <screenshot.png>
#>
[CmdletBinding()]
param(
    [string]$Label = 'snapshot',
    [string]$OutputRoot,
    [string]$ExePath,
    [switch]$RevealValues,
    [switch]$NoVisual,
    [string]$FromTreeJson,
    [string]$FromImage,
    [switch]$Quiet
)

$ErrorActionPreference = 'Stop'
$pkg = $PSScriptRoot
$script:RevealValues = [bool]$RevealValues
$script:Quiet = [bool]$Quiet
$script:LogFile = $null

& (Join-Path $pkg 'safety\Test-ReadOnlySafety.ps1') -PackageRoot $pkg | Out-Null
if ($LASTEXITCODE -ne 0) { Write-Host 'Aborting: read-only safety self-check failed.' -ForegroundColor Red; exit 1 }

foreach ($lib in @('Common.ps1', 'Labels.ps1', 'Target.ps1', 'Capture.ps1', 'Engine.ps1', 'Modules.ps1', 'Dialogs.ps1', 'Visual.ps1', 'Output.ps1')) { . (Join-Path $pkg ('lib\' + $lib)) }

if ([string]::IsNullOrEmpty($OutputRoot)) { $OutputRoot = Join-Path $pkg 'output' }
New-Item -ItemType Directory -Force -Path $OutputRoot | Out-Null
$run = New-RunFolder -Root $OutputRoot -Label $Label
$script:LogFile = Join-Path $run 'locator.log'
$mode = 'live'; if ($FromTreeJson -or $FromImage) { $mode = 'offline' }
$result = [ordered]@{ Tool = $script:ToolName; ToolVersion = $script:ToolVersion; Mode = $mode; Source = (($FromTreeJson, $FromImage) | Where-Object { $_ }) -join ' + '
    Label = $Label; Started = (Get-Date -Format 'yyyy-MM-dd HH:mm:ss'); Machine = $env:COMPUTERNAME; PowerShell = $PSVersionTable.PSVersion.ToString()
    Target = $null; Capture = $null; Analysis = $null; Verdict = '' }
Write-Log ($script:ToolName + ' ' + $script:ToolVersion + ' mode=' + $mode + ' out=' + $run)

$nodes = $null; $visual = $null; $exit = 0
try {
    if ($mode -eq 'offline') {
        if ($FromTreeJson) { $nodes = Import-SavedTree -Path $FromTreeJson; $result.Capture = [pscustomobject]@{ Nodes = @($nodes).Count; Seconds = 0; StopReason = '' } }
        else { $nodes = @() }
        if ($FromImage) { $visual = Measure-VisualFile -Path $FromImage } else { $visual = [pscustomobject]@{ Available = $false; Reason = 'offline run without image' } }
    }
    else {
        Add-Type -AssemblyName UIAutomationClient; Add-Type -AssemblyName UIAutomationTypes
        $proc = Get-VyaparProcessInfo -ExePath $ExePath
        $inv = Get-VyaparWindowInventory -ProcInfo $proc
        $fg = Get-ForegroundInfo -ProcInfo $proc
        $result.Target = [pscustomobject]@{ ExecutablePath = $proc.ExecutablePath; ProductVersion = $proc.ProductVersion; VyaparPids = $proc.VyaparPids; MainPid = $proc.MainPid
            ExcludedProcesses = $proc.ExcludedProcesses; WindowStatus = $inv.Status; WindowMessage = $inv.Message; Windows = $inv.Windows; Foreground = $fg }
        if ($inv.Status -ne 'OK') { $result.Verdict = 'STOP: ' + $inv.Status + ' ' + $inv.Message; $exit = 2 }
        else {
            $cap = Get-LiveNodes -Root $inv.Element
            if ($cap.Nodes.Count -lt 50) { Start-Sleep -Seconds 3; $cap = Get-LiveNodes -Root $inv.Element }
            $nodes = $cap.Nodes
            $result.Capture = [pscustomobject]@{ Nodes = $cap.Nodes.Count; Seconds = $cap.Seconds; StopReason = $cap.StopReason }
            if ($NoVisual) { $visual = [pscustomobject]@{ Available = $false; Reason = '-NoVisual' } }
            elseif (-not $fg.VyaparHasFocus) { $visual = [pscustomobject]@{ Available = $false; Reason = 'Vyapar is not the foreground window, a screenshot would show other windows' } }
            else {
                $w = @($inv.Windows | Where-Object { $_.Role -eq 'TARGET main window' })[0]
                $visual = Measure-VisualWindow -X ([math]::Max(0, $w.X)) -Y ([math]::Max(0, $w.Y)) -W ($w.W - [math]::Max(0, -$w.X) * 2) -H ($w.H - [math]::Max(0, -$w.Y) * 2)
            }
        }
    }
    if ($null -ne $nodes) {
        $an = Invoke-LocatorV2Analysis -Nodes $nodes -Visual $visual
        if ($result.Target) {
            foreach ($w in @($result.Target.Windows | Where-Object { $_.Role -like 'UNEXPECTED*' })) { $an.Decisions += ('STOP: ' + $w.Role + ' (class ' + $w.ClassName + ').') }
            if (@($result.Target.Windows | Where-Object { $_.Role -like 'UNEXPECTED*' }).Count) { $an.Verdict = 'STOP' }
        }
        $result.Analysis = $an; $result.Verdict = $an.Verdict
        if ($an.Verdict -like 'STOP*') { $exit = 3 } elseif ($an.Verdict -ne 'READY (read-only verification)') { $exit = 4 }
        Write-Log ('State: ' + $an.State + ' | Verdict: ' + $an.Verdict)
    }
}
catch { $result.Verdict = 'ERROR: ' + $_.Exception.Message; Write-Log ('Run failed: ' + $_.Exception.Message + ' @ ' + $_.InvocationInfo.PositionMessage) 'ERROR'; $exit = 5 }
finally {
    try {
        Save-V2Outputs -Result ([pscustomobject]$result) -Nodes $nodes -RunFolder $run
        if (-not $script:Quiet) { Write-Host ([System.IO.File]::ReadAllText((Join-Path $run 'summary.txt'))) }
    } catch { Write-Log ('Could not write outputs: ' + $_.Exception.Message) 'ERROR'; if ($exit -eq 0) { $exit = 5 } }
}
if (-not $script:Quiet) { Write-Host ('Results: ' + $run) -ForegroundColor Green }
exit $exit
