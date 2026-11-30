# Test-ReadOnlySafety.ps1 - static self-check. Scans this package's own scripts for any call that
# could click, type, save, print, delete or send anything. Exits with code 0 when clean, 1 otherwise.
# Run-Explorer.ps1 runs this first and refuses to start if it fails.
# The pattern list lives in forbidden-patterns.txt (one regular expression per line).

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

$files = @()
$files += @(Get-ChildItem -LiteralPath $PackageRoot -Filter '*.ps1' -File -ErrorAction SilentlyContinue)
$files += @(Get-ChildItem -LiteralPath (Join-Path $PackageRoot 'scripts') -Filter '*.ps1' -File -ErrorAction SilentlyContinue)

$problems = 0
foreach ($f in $files) {
    if ($f.Name -eq 'Test-ReadOnlySafety.ps1') { continue }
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
    Write-Host ('SAFETY CHECK FAILED: ' + $problems + ' forbidden construct(s) found. Nothing was run against Vyapar.') -ForegroundColor Red
    exit 1
}
Write-Host ('Safety check passed: ' + $files.Count + ' script(s) scanned, no click/type/save/print/delete constructs found.') -ForegroundColor Green
exit 0
