# Test-OfflineFixtures.ps1 - runs the locator in OFFLINE mode against VyaparExplorer ui-tree JSON
# files (no Vyapar, no UI Automation) and checks the results against what the explorer evidence shows.

param(
    [string]$ExplorerRun = (Join-Path (Split-Path -Parent (Split-Path -Parent $PSScriptRoot)) 'VyaparExplorer\output\run-20261124-182858')
)

$pkg = Split-Path -Parent $PSScriptRoot
$main = Join-Path $pkg 'Run-FieldLocator.ps1'
$outRoot = Join-Path $pkg ('output\selftest-' + (Get-Date -Format 'yyyyMMdd-HHmmss'))
New-Item -ItemType Directory -Force -Path $outRoot | Out-Null

$script:pass = 0
$script:fail = 0
$log = New-Object System.Collections.Generic.List[string]
function Assert-That {
    param([string]$Stage, [string]$What, $Actual, $Expected)
    $ok = ([string]$Actual -eq [string]$Expected)
    $line = ('{0} {1,-28} {2,-44} expected={3} actual={4}' -f $(if ($ok) { 'PASS' } else { 'FAIL' }), $Stage, $What, $Expected, $Actual)
    if ($ok) { $script:pass++ } else { $script:fail++ }
    $log.Add($line)
    Write-Host $line -ForegroundColor $(if ($ok) { 'Green' } else { 'Red' })
}

function Invoke-Stage {
    param([string]$Stage)
    $json = Join-Path $ExplorerRun ('ui-tree\' + $Stage + '\w1_Chrome_WidgetWin_1.json')
    $dir = Join-Path $outRoot $Stage
    & $main -FromExplorerJson $json -OutputRoot $dir -Label $Stage *> $null
    $res = Get-ChildItem -LiteralPath $dir -Recurse -Filter 'locator-result.json' | Select-Object -First 1
    $obj = ConvertFrom-Json -InputObject ([System.IO.File]::ReadAllText($res.FullName))
    $map = @{}
    foreach ($c in (@($obj.Analysis.Controls) + @($obj.Analysis.RowControls))) { $map[$c.Key] = $c }
    return @{ R = $obj; C = $map }
}

$s = Invoke-Stage '03-sale-invoices-list'
Assert-That '03-sale-invoices-list' 'FormState' $s.R.Analysis.FormState 'SaleFormNotDetected'
Assert-That '03-sale-invoices-list' 'partyField.Status' $s.C['partyField'].Status 'NO-FORM'

$s = Invoke-Stage '04-new-sale-invoice-empty'
Assert-That '04-new-sale-invoice-empty' 'FormState' $s.R.Analysis.FormState 'SaleFormVisible'
Assert-That '04-new-sale-invoice-empty' 'rows' (@($s.R.Analysis.RowIndices) -join ',') '0,1'
foreach ($k in @('partyField', 'partyPhone', 'invoiceNumber', 'invoiceDate', 'stateOfSupply', 'lineItemTable', 'roundOffToggle', 'roundOffAmount', 'total', 'save', 'saveOrShare', 'closeWindow', 'addRow')) {
    Assert-That '04-new-sale-invoice-empty' ($k + '.Status') $s.C[$k].Status 'FOUND'
}
foreach ($k in @('row0.item', 'row0.qty', 'row0.unit', 'row0.rate', 'row0.discountPercent', 'row0.discountAmount', 'row0.taxPercent', 'row0.taxAmount', 'row0.amount', 'row1.amount')) {
    Assert-That '04-new-sale-invoice-empty' ($k + '.Status') $s.C[$k].Status 'FOUND'
}
Assert-That '04-new-sale-invoice-empty' 'saveOrShare.AutomationId' $s.C['saveOrShare'].AutomationId 'submitSend'
Assert-That '04-new-sale-invoice-empty' 'saveOrShare.IdReliability' $s.C['saveOrShare'].IdReliability 'state-dependent'
Assert-That '04-new-sale-invoice-empty' 'save.NameCheck' $s.C['save'].NameCheck 'ok'
Assert-That '04-new-sale-invoice-empty' 'print.Status' $s.C['print'].Status 'UNVERIFIED'
Assert-That '04-new-sale-invoice-empty' 'received.Status' $s.C['received'].Status 'NOT-PRESENT'
Assert-That '04-new-sale-invoice-empty' 'invoiceNumber.ControlType' $s.C['invoiceNumber'].ControlType 'Edit'

$s = Invoke-Stage '05-business-company-selector'
Assert-That '05-business-company-selector' 'FormState' $s.R.Analysis.FormState 'FormHiddenByPopup'
Assert-That '05-business-company-selector' 'partyField.Status' $s.C['partyField'].Status 'UNVERIFIED'

$s = Invoke-Stage '06-customer-dropdown-open'
Assert-That '06-customer-dropdown-open' 'FormState' $s.R.Analysis.FormState 'SaleFormVisible'
Assert-That '06-customer-dropdown-open' 'firmSelector.Status' $s.C['firmSelector'].Status 'FOUND'
Assert-That '06-customer-dropdown-open' 'firmSelector.DisplayText masked' ([string]$s.C['firmSelector'].DisplayText -like '<*') 'True'

$s = Invoke-Stage '08-tax-and-totals'
Assert-That '08-tax-and-totals' 'FormState' $s.R.Analysis.FormState 'SaleFormVisible'
Assert-That '08-tax-and-totals' 'rows' (@($s.R.Analysis.RowIndices) -join ',') '0,1,2'
foreach ($k in @('paymentType', 'received', 'fullyPaid', 'balance', 'total', 'firmSelector', 'firmDropdown', 'save', 'saveOrShare', 'row2.item', 'row2.taxPercent')) {
    Assert-That '08-tax-and-totals' ($k + '.Status') $s.C[$k].Status 'FOUND'
}
Assert-That '08-tax-and-totals' 'saveOrShare.AutomationId' $s.C['saveOrShare'].AutomationId 'generateEinvoice'
Assert-That '08-tax-and-totals' 'paymentType.ControlType' $s.C['paymentType'].ControlType 'Button'
Assert-That '08-tax-and-totals' 'qty value masked in Name' ([string]$s.C['row1.qty'].Name -notmatch '\d{2}') 'True'

$s = Invoke-Stage '10-save-print-footer'
Assert-That '10-save-print-footer' 'FormState' $s.R.Analysis.FormState 'FormHiddenByPopup'
foreach ($k in @('print', 'saveAndNew', 'share', 'eInvoice', 'eWayBill')) {
    Assert-That '10-save-print-footer' ($k + '.Status') $s.C[$k].Status 'FOUND'
}
Assert-That '10-save-print-footer' 'print.NameCheck' $s.C['print'].NameCheck 'ok'

$summary = ('TOTAL: ' + $script:pass + ' passed, ' + $script:fail + ' failed')
$log.Add($summary)
[System.IO.File]::WriteAllText((Join-Path $outRoot 'test-results.txt'), ($log -join "`r`n"), (New-Object System.Text.UTF8Encoding($true)))
Write-Host $summary
Write-Host ('Details: ' + $outRoot)
if ($script:fail -gt 0) { exit 1 }
exit 0
