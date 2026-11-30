# Common.ps1 - shared helpers for VyaparFieldLocatorV2 (READ-ONLY). Dot-sourced. PS 5.1. ASCII only.

$script:ToolName = 'VyaparFieldLocatorV2'
$script:ToolVersion = '2.0.0'

function Write-Log {
    param([string]$Message, [string]$Level = 'INFO')
    $line = '{0} [{1}] {2}' -f (Get-Date -Format 'yyyy-MM-dd HH:mm:ss'), $Level, $Message
    if ($script:LogFile) { try { Add-Content -LiteralPath $script:LogFile -Value $line -Encoding UTF8 } catch { } }
    if ($script:Quiet) { return }
    if ($Level -eq 'ERROR') { Write-Host $line -ForegroundColor Red }
    elseif ($Level -eq 'WARN') { Write-Host $line -ForegroundColor Yellow }
    else { Write-Host $line }
}

function Write-Utf8File {
    param([string]$Path, [string]$Text)
    [System.IO.File]::WriteAllText($Path, $Text, (New-Object System.Text.UTF8Encoding($true)))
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

# Everything that is not a known Vyapar UI label is masked (length only) unless -RevealValues.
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
    if ($Node.PSObject.Properties['ValueReadError'] -and $Node.ValueReadError) { return 'unreadable' }
    $v = [string]$prop.Value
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
    $i = 1
    while (Test-Path -LiteralPath $run) { $run = Join-Path $Root ('locate-' + $stamp + '-' + $safe + '-' + $i); $i++ }
    New-Item -ItemType Directory -Force -Path $run | Out-Null
    return $run
}

function Get-StableClassTokens {
    param([string]$ClassName)
    if ([string]::IsNullOrEmpty($ClassName)) { return '' }
    $keep = @()
    foreach ($t in ($ClassName -split '\s+')) {
        if ($t -eq '' -or $t -match '^jss\d+$' -or $t -match '-\d+$') { continue }
        $keep += ($t -replace '___[A-Za-z0-9]{5}$', '___*')
    }
    return (($keep | Select-Object -First 6) -join ' ')
}
