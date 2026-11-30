# Test-WorkflowSafety.ps1 - static safety gate for VyaparSaleWorkflow. Exit 0 = pass, 1 = fail.
#  1. All 65 read-only forbidden patterns of VyaparFieldLocatorV2 apply to EVERY script of this package,
#     except that the input primitives listed in input-tokens.txt are tolerated in lib\Input.ps1 ONLY.
#  2. In lib\Input.ps1 every function that uses an input primitive must call Assert-InputAllowed.
#  3. The deny-list in lib\Input.ps1 must contain every commit / destructive AutomationId.
#  4. No script may contain a literal path to SAVED-state transitions (Set-WfState ... 'SAVED').
param([string]$PackageRoot)
if ([string]::IsNullOrEmpty($PackageRoot)) { $PackageRoot = Split-Path -Parent $PSScriptRoot }
$v2Patterns = Join-Path (Split-Path -Parent $PackageRoot) 'VyaparFieldLocatorV2\safety\forbidden-patterns.txt'
$tokFile = Join-Path $PSScriptRoot 'input-tokens.txt'
if (-not (Test-Path -LiteralPath $v2Patterns) -or -not (Test-Path -LiteralPath $tokFile)) { Write-Host 'SAFETY GATE FAILED: pattern files missing.' -ForegroundColor Red; exit 1 }
$patterns = @(Get-Content -LiteralPath $v2Patterns | Where-Object { $_.Trim() -ne '' })
$inputTokens = @(Get-Content -LiteralPath $tokFile | Where-Object { $_.Trim() -ne '' })
$inputFile = Join-Path $PackageRoot 'lib\Input.ps1'
$problems = 0
$files = @(Get-ChildItem -LiteralPath $PackageRoot -Filter '*.ps1' -File -Recurse | Where-Object { $_.FullName -notlike (Join-Path $PackageRoot 'output\*') -and $_.FullName -ne $PSCommandPath })
foreach ($f in $files) {
    $isInput = ($f.FullName -eq $inputFile)
    $n = 0
    foreach ($line in (Get-Content -LiteralPath $f.FullName)) {
        $n++
        foreach ($p in $patterns) {
            if ($line -match ('(?i)' + $p)) {
                if ($isInput -and ($inputTokens -contains $p)) { continue }
                Write-Host ('FORBIDDEN: ' + $f.Name + ':' + $n + ' [' + $p + ']') -ForegroundColor Red; $problems++
            }
        }
        # tests\ is exempt from this one rule: it contains the negative test proving the SAVED transition throws
        if ($f.FullName -notlike (Join-Path $PackageRoot 'tests\*') -and $line -match "Set-WfState[^\r\n]*-To\s+'SAVED'") { Write-Host ('FORBIDDEN: ' + $f.Name + ':' + $n + ' transition to SAVED') -ForegroundColor Red; $problems++ }
    }
}
# rule 2: AST check of lib\Input.ps1
if (-not (Test-Path -LiteralPath $inputFile)) { Write-Host 'SAFETY GATE FAILED: lib\Input.ps1 missing' -ForegroundColor Red; exit 1 }
$tok = $null; $err = $null
$ast = [System.Management.Automation.Language.Parser]::ParseFile($inputFile, [ref]$tok, [ref]$err)
$funcs = $ast.FindAll({ param($a) $a -is [System.Management.Automation.Language.FunctionDefinitionAst] }, $true)
foreach ($fn in $funcs) {
    if ($fn.Name -in @('Assert-InputAllowed', 'Get-InputPolicy')) { continue }
    $body = $fn.Body.Extent.Text
    $usesInput = $false; foreach ($p in $inputTokens) { if ($body -match ('(?i)' + $p)) { $usesInput = $true } }
    if ($usesInput -and $body -notmatch 'Assert-InputAllowed') { Write-Host ('UNGATED INPUT: function ' + $fn.Name + ' uses an input primitive without Assert-InputAllowed') -ForegroundColor Red; $problems++ }
}
# rule 3: deny-list completeness
$src = [System.IO.File]::ReadAllText($inputFile)
foreach ($id in @('submit', 'submitSend', 'submitPrint', 'submitNew', 'generateEinvoice', 'generateEWB', 'delete', 'cancelInvoice', 'closeFinancialYear', 'saveBtn', 'saveItemBtn')) {
    if ($src -notmatch ("'" + [regex]::Escape($id) + "'")) { Write-Host ('DENY-LIST INCOMPLETE: ' + $id) -ForegroundColor Red; $problems++ }
}
if ($problems -gt 0) { Write-Host ('WORKFLOW SAFETY GATE FAILED: ' + $problems + ' problem(s).') -ForegroundColor Red; exit 1 }
Write-Host ('Workflow safety gate passed: ' + $files.Count + ' script(s), ' + $patterns.Count + ' patterns, input primitives confined to lib\Input.ps1 and gated.') -ForegroundColor Green
exit 0
