<#
.SYNOPSIS
    VyaparFieldLocator - READ-ONLY UI Automation field locator for the Vyapar New Sale Invoice form.

.DESCRIPTION
    Takes one snapshot of the visible Vyapar window and reports, for every invoice-form control
    (firm, customer, invoice number/date, item rows, qty, rate, discount, tax, amount, round-off,
    total, received, payment type, balance, Save, Print ...):
      status (FOUND / DUPLICATE / MISSING / NOT-PRESENT / UNVERIFIED / NO-FORM), control type,
      AutomationId and how reliable it is, supported UIA patterns, and masked current value.

    It never clicks, types, sets values, moves keyboard focus, expands, selects, saves or prints.
    You open the form in Vyapar yourself; this tool only reads.

.EXAMPLE
    .\Run-FieldLocator.ps1
.EXAMPLE
    .\Run-FieldLocator.ps1 -Label after-adding-item
.EXAMPLE
    .\Run-FieldLocator.ps1 -FromExplorerJson ..\VyaparExplorer\output\run-...\ui-tree\04-new-sale-invoice-empty\w1_Chrome_WidgetWin_1.json
#>
[CmdletBinding()]
param(
    [string]$Label = 'form',
    [string]$OutputRoot,
    [string]$ExePath,
    [switch]$RevealValues,
    [int]$MaxNodes = 6000,
    [int]$MaxDepth = 60,
    [int]$TimeLimitSeconds = 60,
    [string]$FromExplorerJson
)

$ErrorActionPreference = 'Stop'
$packageRoot = $PSScriptRoot
$script:RevealValues = [bool]$RevealValues
$script:LogFile = $null

# ---- 1. static safety self-check (fails closed) ----
& (Join-Path $packageRoot 'safety\Test-ReadOnlySafety.ps1') -PackageRoot $packageRoot
if ($LASTEXITCODE -ne 0) {
    Write-Host 'Aborting: the package failed its read-only safety self-check.' -ForegroundColor Red
    exit 1
}

foreach ($lib in @('Common.ps1', 'FieldRules.ps1', 'Target.ps1', 'Capture.ps1', 'Locate.ps1', 'Output.ps1')) {
    . (Join-Path $packageRoot ('lib\' + $lib))
}

if ($PSVersionTable.PSVersion.Major -lt 5) { Write-Host 'Windows PowerShell 5.1 or newer is required.' -ForegroundColor Red; exit 1 }

if ([string]::IsNullOrEmpty($OutputRoot)) { $OutputRoot = Join-Path $packageRoot 'output' }
New-Item -ItemType Directory -Force -Path $OutputRoot | Out-Null
$runFolder = New-RunFolder -Root $OutputRoot -Label $Label
$script:LogFile = Join-Path $runFolder 'locator.log'

$mode = 'live'
if ($FromExplorerJson) { $mode = 'offline' }

$result = [ordered]@{
    Tool = $script:ToolName; ToolVersion = $script:ToolVersion; Mode = $mode; Source = $FromExplorerJson
    Label = $Label; Started = (Get-Date -Format 'yyyy-MM-dd HH:mm:ss'); Machine = $env:COMPUTERNAME
    PowerShell = $PSVersionTable.PSVersion.ToString(); RunAsAdmin = (Test-IsAdmin); RevealValues = $script:RevealValues
    Target = $null; Capture = $null; Analysis = $null; PreviousRun = ''; IdDrift = @(); Verdict = ''
}
Write-Log ($script:ToolName + ' ' + $script:ToolVersion + ' started. Mode=' + $mode + ' Output=' + $runFolder)

$nodes = $null
$exitCode = 0
try {
    if ($mode -eq 'offline') {
        if (-not (Test-Path -LiteralPath $FromExplorerJson)) { throw ('File not found: ' + $FromExplorerJson) }
        $nodes = Import-ExplorerNodes -Path $FromExplorerJson
        $result.Capture = [pscustomobject]@{ Nodes = @($nodes).Count; Seconds = 0; StopReason = ''; Retried = $false }
        Write-Log ('Offline: loaded ' + @($nodes).Count + ' explorer nodes. No UI Automation calls are made.')
    }
    else {
        Add-Type -AssemblyName UIAutomationClient
        Add-Type -AssemblyName UIAutomationTypes
        $proc = Get-VyaparProcessInfo -ExePath $ExePath
        Write-Log ('VyaparApp.exe processes: ' + $proc.VyaparPids.Count + '; excluded child processes: ' + @($proc.ExcludedProcesses).Count +
            ' (automation-flagged: ' + @($proc.ExcludedProcesses | Where-Object { $_.AutomationFlagged }).Count + ')')
        $win = Get-VyaparTargetWindow -ProcInfo $proc
        $result.Target = [pscustomobject]@{
            ExecutablePath = $proc.ExecutablePath; ProductVersion = $proc.ProductVersion; VyaparPids = $proc.VyaparPids
            MainPid = $proc.MainPid; ExcludedProcesses = $proc.ExcludedProcesses
            WindowStatus = $win.Status; WindowMessage = $win.Message; WindowCandidates = $win.Candidates
        }
        Write-Log ('Window: ' + $win.Status + ' ' + $win.Message)
        if ($win.Status -ne 'OK') {
            $result.Verdict = 'NO_TARGET: ' + $win.Message
            $exitCode = 2
        }
        else {
            $cap = Get-LiveNodes -Root $win.Element -MaxDepth $MaxDepth -MaxNodes $MaxNodes -TimeLimitSeconds $TimeLimitSeconds
            $retried = $false
            if ($cap.Nodes.Count -lt 50) {
                Write-Log 'Tree very small; Chromium builds its accessibility tree lazily. Waiting 3s and reading once more (no interaction).' 'WARN'
                Start-Sleep -Seconds 3
                $cap = Get-LiveNodes -Root $win.Element -MaxDepth $MaxDepth -MaxNodes $MaxNodes -TimeLimitSeconds $TimeLimitSeconds
                $retried = $true
            }
            $nodes = $cap.Nodes
            $result.Capture = [pscustomobject]@{ Nodes = $cap.Nodes.Count; Seconds = $cap.Seconds; StopReason = $cap.StopReason; Retried = $retried }
            Write-Log ('Captured ' + $cap.Nodes.Count + ' nodes in ' + $cap.Seconds + 's ' + $cap.StopReason)
        }
    }

    if ($nodes) {
        $analysis = Invoke-FieldLocate -Nodes $nodes
        $result.Analysis = $analysis
        $result.Verdict = $analysis.Verdict
        $prev = Get-PreviousResult -OutputRoot $OutputRoot -CurrentFolder $runFolder -Mode $mode
        if ($prev) {
            $result.PreviousRun = [string]$prev.Started + ' ' + [string]$prev.Label
            $result.IdDrift = @(Compare-WithPrevious -Current $analysis -Previous $prev)
        }
        if ($analysis.Verdict -ne 'PASS') { $exitCode = 3 }
        Write-Log ('Form state: ' + $analysis.FormState + '. Verdict: ' + $analysis.Verdict + '. Problems: ' + @($analysis.Problems).Count)
    }
}
catch {
    $result.Verdict = 'ERROR: ' + $_.Exception.Message
    Write-Log ('Run failed: ' + $_.Exception.Message) 'ERROR'
    $exitCode = 4
}
finally {
    try {
        $resObj = [pscustomobject]$result
        Save-LocatorOutputs -Result $resObj -Nodes $nodes -RunFolder $runFolder
        Write-Host ''
        Write-Host ([System.IO.File]::ReadAllText((Join-Path $runFolder 'summary.txt')))
    } catch {
        Write-Log ('Could not write outputs: ' + $_.Exception.Message) 'ERROR'
        if ($exitCode -eq 0) { $exitCode = 4 }
    }
}
Write-Host ('Results: ' + $runFolder) -ForegroundColor Green
exit $exitCode
