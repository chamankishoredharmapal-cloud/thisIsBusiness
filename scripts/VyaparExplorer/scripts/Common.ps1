# Common.ps1 - shared helpers for VyaparExplorer (READ-ONLY reconnaissance tool).
# Dot-sourced by Run-Explorer.ps1. Windows PowerShell 5.1 compatible. ASCII only.
# This file never interacts with Vyapar. It only logs and writes files into the output folder.

$script:ToolVersion = '1.0.0'

function Write-Log {
    param(
        [string]$Message,
        [string]$Level = 'INFO'
    )
    $line = '{0} [{1}] {2}' -f (Get-Date -Format 'yyyy-MM-dd HH:mm:ss'), $Level, $Message
    if ($script:LogFile) {
        try { Add-Content -LiteralPath $script:LogFile -Value $line -Encoding UTF8 } catch { }
    }
    if ($Level -eq 'ERROR') { Write-Host $line -ForegroundColor Red }
    elseif ($Level -eq 'WARN') { Write-Host $line -ForegroundColor Yellow }
    else { Write-Host $line }
}

function Write-Utf8File {
    param(
        [string]$Path,
        [string]$Text
    )
    $enc = New-Object System.Text.UTF8Encoding($true)
    [System.IO.File]::WriteAllText($Path, $Text, $enc)
}

function Save-Json {
    param(
        $Object,
        [string]$Path,
        [int]$Depth = 6
    )
    $json = ConvertTo-Json -InputObject $Object -Depth $Depth
    Write-Utf8File -Path $Path -Text $json
}

function ConvertTo-SafeName {
    param([string]$Text)
    if ([string]::IsNullOrEmpty($Text)) { return 'unnamed' }
    $s = $Text -replace '[^A-Za-z0-9_\-]', '_'
    if ($s.Length -gt 60) { $s = $s.Substring(0, 60) }
    return $s
}

function Limit-Text {
    param(
        [string]$Text,
        [int]$Max
    )
    if ($null -eq $Text) { return '' }
    $t = $Text -replace '[\r\n\t]+', ' '
    if ($t.Length -gt $Max) { return ($t.Substring(0, $Max) + '...') }
    return $t
}

function Test-IsAdmin {
    try {
        $id = [Security.Principal.WindowsIdentity]::GetCurrent()
        $pr = New-Object Security.Principal.WindowsPrincipal($id)
        return $pr.IsInRole([Security.Principal.WindowsBuiltInRole]::Administrator)
    } catch {
        return $false
    }
}

# Privacy filter for UI text (names, help text). Values of controls are NEVER read by this tool;
# only the Name/HelpText properties of elements are recorded, and these are masked when they look
# like row data (list/grid/tree items) or numeric data (4 or more digits).
function Protect-Text {
    param(
        [string]$Text,
        [string]$ControlType
    )
    if ([string]::IsNullOrEmpty($Text)) { return '' }
    if ($script:NoRedaction) { return (Limit-Text -Text $Text -Max 200) }
    $mask = $false
    $why = 'text'
    if (@('ListItem', 'DataItem', 'TreeItem') -contains $ControlType) {
        $mask = $true
        $why = 'row-item'
    }
    elseif ($script:MaskAllText -and (@('Text', 'Custom', 'Document', 'Pane') -contains $ControlType)) {
        $mask = $true
        $why = 'text'
    }
    elseif (([regex]::Matches($Text, '\d')).Count -ge 4) {
        $mask = $true
        $why = 'numeric'
    }
    if ($mask) { return ('<redacted:' + $why + ' len=' + $Text.Length + '>') }
    return (Limit-Text -Text $Text -Max 80)
}

function New-RunFolder {
    param([string]$Root)
    $stamp = Get-Date -Format 'yyyyMMdd-HHmmss'
    $run = Join-Path $Root ('run-' + $stamp)
    foreach ($sub in @('', 'logs', 'environment', 'ui-tree', 'screenshots')) {
        $p = $run
        if ($sub -ne '') { $p = Join-Path $run $sub }
        New-Item -ItemType Directory -Force -Path $p | Out-Null
    }
    $script:RunStamp = $stamp
    return $run
}
