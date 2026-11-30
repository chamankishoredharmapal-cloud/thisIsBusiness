<#
.SYNOPSIS
    VyaparExplorer - READ-ONLY UI Automation reconnaissance of Vyapar Desktop.

.DESCRIPTION
    Discovers how Vyapar exposes itself to Windows UI Automation. It NEVER clicks, types, saves,
    prints, edits or deletes anything in Vyapar. You navigate Vyapar yourself; this tool only
    reads the accessibility tree (control types, AutomationIds, names, supported patterns).

    Modes:
      Interactive  (default) guided: environment scan, then one snapshot per workflow screen
      Environment  process / install folder / window discovery only
      Snapshot     one UI tree snapshot of whatever Vyapar currently shows (label it with -Stage)

.EXAMPLE
    .\Run-Explorer.ps1
.EXAMPLE
    .\Run-Explorer.ps1 -Mode Snapshot -Stage new-invoice-form
.EXAMPLE
    .\Run-Explorer.ps1 -Mode Environment
#>
[CmdletBinding()]
param(
    [ValidateSet('Interactive', 'Environment', 'Snapshot')]
    [string]$Mode = 'Interactive',
    [string]$Stage = 'manual',
    [string]$ProcessNamePattern = 'vyapar',
    [int[]]$TargetPid,
    [string]$OutputRoot,
    [ValidateSet('Raw', 'Control', 'Content')]
    [string]$View = 'Raw',
    [int]$MaxDepth = 40,
    [int]$MaxNodes = 4000,
    [int]$MaxChildren = 150,
    [int]$MaxDataChildren = 12,
    [int]$TimeLimitSeconds = 120,
    [switch]$Screenshot,
    [int]$CountdownSeconds = 6,
    [switch]$MaskAllText,
    [switch]$NoRedaction,
    [switch]$NoZip
)

$ErrorActionPreference = 'Stop'
$script:Mode = $Mode
$script:View = $View
$script:MaxDepth = $MaxDepth
$script:MaxNodes = $MaxNodes
$script:MaxChildren = $MaxChildren
$script:MaxDataChildren = $MaxDataChildren
$script:TimeLimitSeconds = $TimeLimitSeconds
$script:Screenshot = [bool]$Screenshot
$script:MaskAllText = [bool]$MaskAllText
$script:NoRedaction = [bool]$NoRedaction
$script:StageResults = New-Object System.Collections.Generic.List[object]
$script:LogFile = $null

if ($null -eq $TargetPid) { $TargetPid = @() }
$packageRoot = $PSScriptRoot
$scriptsDir = Join-Path $packageRoot 'scripts'

# ---- 1. Static safety self-check (fails closed) -------------------------------------------------
& (Join-Path $scriptsDir 'Test-ReadOnlySafety.ps1') -PackageRoot $packageRoot
if ($LASTEXITCODE -ne 0) {
    Write-Host 'Aborting: the package failed its read-only safety self-check.' -ForegroundColor Red
    exit 1
}

. (Join-Path $scriptsDir 'Common.ps1')
. (Join-Path $scriptsDir 'Native.ps1')
. (Join-Path $scriptsDir 'Environment.ps1')
. (Join-Path $scriptsDir 'Snapshot.ps1')
. (Join-Path $scriptsDir 'Report.ps1')

if ($PSVersionTable.PSVersion.Major -lt 5) {
    Write-Host 'Windows PowerShell 5.1 or newer is required.' -ForegroundColor Red
    exit 1
}

if ([string]::IsNullOrEmpty($OutputRoot)) { $OutputRoot = Join-Path $packageRoot 'output' }
New-Item -ItemType Directory -Force -Path $OutputRoot | Out-Null
$script:RunFolder = New-RunFolder -Root $OutputRoot
$script:LogFile = Join-Path $script:RunFolder 'logs\explorer.log'

try {
    Add-Type -AssemblyName UIAutomationClient
    Add-Type -AssemblyName UIAutomationTypes
    [VyNative]::MakeDpiAware()
} catch {
    Write-Host ('Could not load Windows UI Automation assemblies: ' + $_.Exception.Message) -ForegroundColor Red
    exit 1
}

Write-Log ('VyaparExplorer ' + $script:ToolVersion + ' started. Mode=' + $Mode + '. Output=' + $script:RunFolder)
Write-Log ('PowerShell ' + $PSVersionTable.PSVersion + ', admin=' + (Test-IsAdmin))

$runInfo = [pscustomobject]@{
    ToolVersion       = $script:ToolVersion
    Started           = (Get-Date -Format 'yyyy-MM-dd HH:mm:ss')
    Machine           = $env:COMPUTERNAME
    OS                = [System.Environment]::OSVersion.VersionString
    PowerShell        = $PSVersionTable.PSVersion.ToString()
    RunAsAdmin        = (Test-IsAdmin)
    Mode              = $Mode
    View              = $View
    ProcessNamePattern = $ProcessNamePattern
    NoRedaction       = [bool]$NoRedaction
    MaskAllText       = [bool]$MaskAllText
    Screenshot        = [bool]$Screenshot
}
Save-Json -Object $runInfo -Path (Join-Path $script:RunFolder 'run-info.json') -Depth 3

$envResult = $null
$zipPath = $null
try {
    # ---- 2. Environment scan ------------------------------------------------------------------
    $envResult = Invoke-EnvironmentScan -NamePattern $ProcessNamePattern -ProcessIds $TargetPid -OutFolder (Join-Path $script:RunFolder 'environment')

    # ---- 3. UI tree snapshots -----------------------------------------------------------------
    if ($Mode -eq 'Snapshot') {
        [void](Invoke-Snapshot -Stage $Stage -NamePattern $ProcessNamePattern -ProcessIds $TargetPid)
    }
    elseif ($Mode -eq 'Interactive') {
        $stages = @(
            @{ Key = '01-home'; Prompt = 'Show the HOME / dashboard screen.' },
            @{ Key = '02-sale-menu'; Prompt = 'Expand the SALE section of the left menu so its sub-items are visible (just open the menu).' },
            @{ Key = '03-sale-invoices-list'; Prompt = 'Open SALE > SALE INVOICES (the list of existing invoices). Do not open any invoice.' },
            @{ Key = '04-new-sale-invoice-empty'; Prompt = 'Click the button that opens a NEW SALE INVOICE so the EMPTY form shows. Do NOT type anything.' },
            @{ Key = '05-business-company-selector'; Prompt = 'If there is a business/company/firm selector on screen, leave it visible (or open it, but do NOT pick anything). If none exists, press Enter to capture anyway or type S to skip.' },
            @{ Key = '06-customer-dropdown-open'; Prompt = 'Click into the CUSTOMER / PARTY field so its suggestion list shows. Do NOT choose or type a customer.' },
            @{ Key = '07-item-area'; Prompt = 'Show the ITEM table area of the empty invoice (open the item dropdown if there is one, but do NOT choose an item).' },
            @{ Key = '08-tax-and-totals'; Prompt = 'Scroll so the TAX / DISCOUNT / TOTALS area of the empty invoice is visible.' },
            @{ Key = '09-payment-area'; Prompt = 'Show the PAYMENT / RECEIVED / BALANCE area of the empty invoice.' },
            @{ Key = '10-save-print-footer'; Prompt = 'Show the footer with the SAVE / PRINT / SHARE buttons. Do NOT click them.' }
        )
        Write-Host ''
        Write-Host '=== INTERACTIVE EXPLORATION ===' -ForegroundColor Cyan
        Write-Host 'You will be asked to navigate Vyapar MANUALLY to each screen. This tool only reads.' -ForegroundColor Cyan
        Write-Host 'NEVER click Save, Print, Delete or edit anything. When finished with the empty new-invoice form,' -ForegroundColor Cyan
        Write-Host 'leave it with Cancel / Back / close WITHOUT saving.' -ForegroundColor Cyan
        Write-Host ''
        $confirm = Read-Host 'Type YES to confirm Vyapar is open with a company loaded and you understand the rules above'
        if ($confirm -ne 'YES') { throw 'Not confirmed. Nothing captured.' }

        foreach ($st in $stages) {
            Write-Host ''
            Write-Host ('--- Stage ' + $st.Key + ' ---') -ForegroundColor Yellow
            Write-Host $st.Prompt
            $ans = Read-Host 'Press Enter to capture this screen, S to skip, Q to finish'
            if ($ans -match '^[Qq]') { break }
            if ($ans -match '^[Ss]') { Write-Log ('Stage ' + $st.Key + ' skipped by user.'); continue }
            if ($script:Screenshot -and $CountdownSeconds -gt 0) {
                Write-Host ('Screenshot is on: bring the Vyapar window to the front now. Capturing in ' + $CountdownSeconds + 's...') -ForegroundColor Magenta
                Start-Sleep -Seconds $CountdownSeconds
            }
            [void](Invoke-Snapshot -Stage $st.Key -NamePattern $ProcessNamePattern -ProcessIds $TargetPid)
        }
        while ($true) {
            $extra = Read-Host 'Optional: type a label for ANY extra screen to capture (e.g. item-dropdown-open), or press Enter to finish'
            if ([string]::IsNullOrWhiteSpace($extra)) { break }
            if ($script:Screenshot -and $CountdownSeconds -gt 0) { Start-Sleep -Seconds $CountdownSeconds }
            [void](Invoke-Snapshot -Stage ('extra-' + $extra) -NamePattern $ProcessNamePattern -ProcessIds $TargetPid)
        }
    }
}
catch {
    Write-Log ('Run stopped: ' + $_.Exception.Message) 'ERROR'
}
finally {
    try {
        Write-RunSummary -EnvInfo $envResult -Path (Join-Path $script:RunFolder 'summary.txt')
        if ($script:Screenshot) {
            Write-Utf8File -Path (Join-Path $script:RunFolder 'screenshots\PRIVATE-README.txt') -Text 'These screenshots may contain private business information (customers, items, balances). Store only under E:\vyaparDOC. Do not upload or share.'
        }
        Write-Log 'Summary written.'
        if (-not $NoZip) {
            $zipPath = New-RunZip -RunFolder $script:RunFolder -OutputRoot $OutputRoot
        }
    } catch {
        Write-Log ('Finalization problem: ' + $_.Exception.Message) 'ERROR'
    }
}

Write-Host ''
Write-Host 'DONE. Bring this back to the development PC:' -ForegroundColor Green
if ($zipPath) { Write-Host ('  ' + $zipPath) -ForegroundColor Green }
Write-Host ('  (or the whole folder) ' + $script:RunFolder) -ForegroundColor Green
