# Common.ps1 - shared helpers (logging, file output, privacy masking). Dot-sourced.
# Touches only the output folder. Windows PowerShell 5.1 compatible. ASCII only.

$script:ToolName = 'VyaparFieldLocator'
$script:ToolVersion = '1.0.0'

function Write-Log {
    param([string]$Message, [string]$Level = 'INFO')
    $line = '{0} [{1}] {2}' -f (Get-Date -Format 'yyyy-MM-dd HH:mm:ss'), $Level, $Message
    if ($script:LogFile) {
        try { Add-Content -LiteralPath $script:LogFile -Value $line -Encoding UTF8 } catch { }
    }
    if ($Level -eq 'ERROR') { Write-Host $line -ForegroundColor Red }
    elseif ($Level -eq 'WARN') { Write-Host $line -ForegroundColor Yellow }
    else { Write-Host $line }
}

function Write-Utf8File {
    param([string]$Path, [string]$Text)
    $enc = New-Object System.Text.UTF8Encoding($true)
    [System.IO.File]::WriteAllText($Path, $Text, $enc)
}

function Save-Json {
    param($Object, [string]$Path, [int]$Depth = 8)
    Write-Utf8File -Path $Path -Text (ConvertTo-Json -InputObject $Object -Depth $Depth)
}

function Limit-Text {
    param([string]$Text, [int]$Max = 80)
    if ($null -eq $Text) { return '' }
    $t = $Text -replace '[\r\n\t]+', ' '
    if ($t.Length -gt $Max) { return ($t.Substring(0, $Max) + '...') }
    return $t
}

# Privacy filter. Anything that is not a known Vyapar UI label is masked (length only),
# unless -RevealValues was given. Firm names, customer/item names, amounts and typed values
# therefore never reach the output files by default.
function Protect-Text {
    param([string]$Text, [string]$AllowRegex)
    if ([string]::IsNullOrEmpty($Text)) { return '' }
    if ($script:RevealValues) { return (Limit-Text -Text $Text -Max 120) }
    if ($Text -like '<redacted*' -or $Text -like '<masked*') { return $Text }
    if ($AllowRegex -and ($Text -match $AllowRegex)) { return (Limit-Text -Text $Text -Max 80) }
    if (Test-KnownLabel -Text $Text) { return $Text }
    return ('<masked len=' + $Text.Length + '>')
}

function Get-ValueState {
    param($Node)
    $prop = $Node.PSObject.Properties['ValueText']
    if ($null -eq $prop) { return 'unknown (offline data)' }
    $v = [string]$prop.Value
    if ($Node.PSObject.Properties['ValueReadError'] -and $Node.ValueReadError) { return 'unreadable' }
    if ([string]::IsNullOrEmpty($v)) { return 'empty' }
    if ($script:RevealValues) { return ('"' + (Limit-Text -Text $v -Max 80) + '"') }
    return ('set (len=' + $v.Length + ')')
}

function New-RunFolder {
    param([string]$Root, [string]$Label)
    $stamp = Get-Date -Format 'yyyyMMdd-HHmmss'
    $safe = ($Label -replace '[^A-Za-z0-9_\-]', '_')
    if ($safe.Length -gt 40) { $safe = $safe.Substring(0, 40) }
    $run = Join-Path $Root ('locate-' + $stamp + '-' + $safe)
    New-Item -ItemType Directory -Force -Path $run | Out-Null
    return $run
}

function Test-IsAdmin {
    try {
        $id = [Security.Principal.WindowsIdentity]::GetCurrent()
        $pr = New-Object Security.Principal.WindowsPrincipal($id)
        return $pr.IsInRole([Security.Principal.WindowsBuiltInRole]::Administrator)
    } catch { return $false }
}

# Class names such as "jss8509" or "MuiInputBase-input-8175" change between renders.
# Returns only the tokens that do not end in a render counter.
function Get-StableClassTokens {
    param([string]$ClassName)
    if ([string]::IsNullOrEmpty($ClassName)) { return '' }
    $keep = @()
    foreach ($t in ($ClassName -split '\s+')) {
        if ($t -eq '') { continue }
        if ($t -match '^jss\d+$') { continue }
        if ($t -match '-\d+$') { continue }
        if ($t -match '___[A-Za-z0-9]{5}$') { $keep += ($t -replace '___[A-Za-z0-9]{5}$', '___*'); continue }
        $keep += $t
    }
    return (($keep | Select-Object -First 6) -join ' ')
}
