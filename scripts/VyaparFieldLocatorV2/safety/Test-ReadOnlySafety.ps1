# Test-ReadOnlySafety.ps1 - static self-check for VyaparFieldLocatorV2.
# Scans every .ps1 file of this package (recursively) for any construct that could click, type,
# select, expand, move keyboard focus, change windows, delete files or use the network.
# Exit code 0 = clean, 1 = forbidden construct found (Run-FieldLocator.ps1 then refuses to run).
# The pattern list lives in forbidden-patterns.txt (one case-insensitive regular expression per line).

param(
    [string]$PackageRoot
)

if ([string]::IsNullOrEmpty($PackageRoot)) { $PackageRoot = Split-Path -Parent $PSScriptRoot }
$patternFile = Join-Path $PSScriptRoot 'forbidden-patterns.txt'
if (-not (Test-Path -LiteralPath $patternFile)) {
    Write-Host 'SAFETY CHECK FAILED: forbidden-patterns.txt is missing.' -ForegroundColor Red
    exit 1
}
$patterns = @(Get-Content -LiteralPath $patternFile | Where-Object { $_.Trim() -ne '' })
if ($patterns.Count -lt 20) {
    Write-Host 'SAFETY CHECK FAILED: forbidden-patterns.txt looks truncated.' -ForegroundColor Red
    exit 1
}

$files = @(Get-ChildItem -LiteralPath $PackageRoot -Filter '*.ps1' -File -Recurse -ErrorAction SilentlyContinue |
    Where-Object { $_.FullName -notlike (Join-Path $PackageRoot 'output\*') })

$problems = 0
foreach ($f in $files) {
    if ($f.FullName -eq $PSCommandPath) { continue }
    $lineNo = 0
    foreach ($line in (Get-Content -LiteralPath $f.FullName)) {
        $lineNo++
        foreach ($p in $patterns) {
            if ($line -match ('(?i)' + $p)) {
                Write-Host ('FORBIDDEN: ' + $f.Name + ':' + $lineNo + '  matches [' + $p + ']') -ForegroundColor Red
                $problems++
            }
        }
    }
}
if ($problems -gt 0) {
    Write-Host ('SAFETY CHECK FAILED: ' + $problems + ' forbidden construct(s). Nothing was run against Vyapar.') -ForegroundColor Red
    exit 1
}
Write-Host ('Safety check passed: ' + $files.Count + ' script(s) scanned against ' + $patterns.Count + ' forbidden patterns.') -ForegroundColor Green
exit 0
