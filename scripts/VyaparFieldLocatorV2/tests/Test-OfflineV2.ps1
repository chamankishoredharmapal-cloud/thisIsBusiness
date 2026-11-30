# Test-OfflineV2.ps1 - offline regression tests for VyaparFieldLocatorV2. No Vyapar, no UI Automation calls.
# Uses saved evidence only: VyaparExplorer trees (EX), full-audit masked trees (FA) and, optionally, the audit
# screenshots (-ImageDir; images are read in memory, never copied into the project).
param(
    [string]$ExplorerRun = 'E:\vyaparDOC\scripts\VyaparExplorer\output\run-20261124-182858\ui-tree',
    [string]$AuditTrees = 'E:\vyaparDOC\full-audit\ui-trees',
    [string]$ImageDir
)
$ErrorActionPreference = 'Stop'
$pkg = Split-Path -Parent $PSScriptRoot
foreach ($lib in @('Common.ps1', 'Labels.ps1', 'Capture.ps1', 'Engine.ps1', 'Modules.ps1', 'Dialogs.ps1', 'Visual.ps1')) { . (Join-Path $pkg ('lib\' + $lib)) }
$script:RevealValues = $false; $script:Quiet = $true
$out = Join-Path $pkg ('output\selftest-' + (Get-Date -Format 'yyyyMMdd-HHmmss')); New-Item -ItemType Directory -Force -Path $out | Out-Null
$log = New-Object System.Collections.Generic.List[string]
$script:pass = 0; $script:fail = 0; $script:skip = 0

function Assert-Equal {
    param([string]$Case, [string]$What, $Actual, $Expected)
    $ok = ([string]$Actual -eq [string]$Expected)
    if ($ok) { $script:pass++ } else { $script:fail++ }
    $line = ('{0} {1,-34} {2,-46} expected={3} actual={4}' -f $(if ($ok) { 'PASS' } else { 'FAIL' }), $Case, $What, $Expected, $Actual)
    $log.Add($line); if (-not $ok) { Write-Host $line -ForegroundColor Red }
}
function Get-Tree { param([string]$Kind, [string]$Name)
    if ($Kind -eq 'EX') { return Import-SavedTree -Path (Join-Path $ExplorerRun ($Name + '\w1_Chrome_WidgetWin_1.json')) }
    return Import-SavedTree -Path (Join-Path $AuditTrees ($Name + '\tree-masked.json')) }
function Get-Status { param($An, [string]$Module, [string]$Key) $r = @($An.Controls | Where-Object { $_.Module -eq $Module -and $_.Key -eq $Key }); if ($r.Count) { return $r[0].Status } return '(absent)' }
function Get-Field { param($An, [string]$Module, [string]$Key, [string]$Prop) $r = @($An.Controls | Where-Object { $_.Module -eq $Module -and $_.Key -eq $Key }); if ($r.Count) { return $r[0].$Prop } return '(absent)' }
function Get-Active { param($An) $m = @($An.Modules | Where-Object { $_.Active }); if ($m.Count) { return $m[0].Module } return '(none)' }
function Get-ModVerdict { param($An, [string]$Module) $m = @($An.Modules | Where-Object { $_.Module -eq $Module }); if ($m.Count) { return $m[0].Verdict } return '(absent)' }
function Test-Overlay { param($An, [string]$Like) return (@($An.Overlays | Where-Object { $_.Kind -like $Like }).Count -gt 0) }
function Get-Visual { param([string]$Tag) if (-not $ImageDir) { return $null }; $f = @(Get-ChildItem -LiteralPath $ImageDir -Filter ('*-' + $Tag + '.jpg')); if ($f.Count) { return Measure-VisualFile -Path $f[0].FullName } return $null }
$noVis = [pscustomobject]@{ Available = $false; Reason = 'offline test without image' }

# ---------- Sale (explorer, unmasked) ----------
$a = Invoke-LocatorV2Analysis -Nodes (Get-Tree EX '04-new-sale-invoice-empty') -Visual $noVis
Assert-Equal 'EX04 sale empty' 'active module' (Get-Active $a) 'Sale'
Assert-Equal 'EX04 sale empty' 'module verdict' (Get-ModVerdict $a 'Sale') 'READY (read-only verification)'
foreach ($k in 'partyField', 'partyPhone', 'invoiceNumber', 'invoiceDate', 'stateOfSupply', 'creditCashSwitch', 'lineItemTable', 'total', 'save', 'saveOrShare', 'closeTab', 'row0.item', 'row0.qty', 'row0.rate', 'row0.discountPercent', 'row0.taxPercent', 'row1.amount') { Assert-Equal 'EX04 sale empty' ($k + ' status') (Get-Status $a 'Sale' $k) 'FOUND' }
Assert-Equal 'EX04 sale empty' 'received status' (Get-Status $a 'Sale' 'received') 'NOT-PRESENT'
Assert-Equal 'EX04 sale empty' 'menuPrint status' (Get-Status $a 'Sale' 'menuPrint') 'UNVERIFIED'
Assert-Equal 'EX04 sale empty' 'save policy' (Get-Field $a 'Sale' 'save' 'ActionPolicy') 'DENY (saves / prints / shares / sends)'
Assert-Equal 'EX04 sale empty' 'saveOrShare id reliability' (Get-Field $a 'Sale' 'saveOrShare' 'IdReliability') 'state-dependent'

$a = Invoke-LocatorV2Analysis -Nodes (Get-Tree EX '06-customer-dropdown-open') -Visual $noVis
Assert-Equal 'EX06 customer list open' 'active module' (Get-Active $a) 'Sale'
Assert-Equal 'EX06 customer list open' 'suggestion overlay detected' (Test-Overlay $a 'Suggestion list*') 'True'
Assert-Equal 'EX06 customer list open' 'firmSelector status' (Get-Status $a 'Sale' 'firmSelector') 'FOUND'

$a = Invoke-LocatorV2Analysis -Nodes (Get-Tree EX '08-tax-and-totals') -Visual $noVis
Assert-Equal 'EX08 sale with items' 'rows' (@($a.Modules | Where-Object { $_.Module -eq 'Sale' })[0].RowNumbers -join ',') '0,1,2'
foreach ($k in 'received', 'fullyPaid', 'balance', 'paymentType', 'row2.item', 'row2.amount') { Assert-Equal 'EX08 sale with items' ($k + ' status') (Get-Status $a 'Sale' $k) 'FOUND' }
Assert-Equal 'EX08 sale with items' 'saveOrShare id' (Get-Field $a 'Sale' 'saveOrShare' 'AutomationId') 'generateEinvoice'
Assert-Equal 'EX08 sale with items' 'paymentType display' (Get-Field $a 'Sale' 'paymentType' 'DisplayText') 'Cash'
Assert-Equal 'EX08 sale with items' 'qty value masked' ([string](Get-Field $a 'Sale' 'row1.qty' 'Name') -like '<*') 'True'

$a = Invoke-LocatorV2Analysis -Nodes (Get-Tree EX '05-business-company-selector') -Visual $noVis
Assert-Equal 'EX05 firm menu open' 'verdict' $a.Verdict 'STOP'
Assert-Equal 'EX05 firm menu open' 'popover detected' (Test-Overlay $a '*menu*') 'True'
$menuOv = @($a.Overlays | Where-Object { $_.Kind -like '*menu*' })[0]
Assert-Equal 'EX05 firm menu open' 'menu item names masked' ([string]$menuOv.Detail -match '<masked len=\d+> \| <masked len=\d+>') 'True'

$a = Invoke-LocatorV2Analysis -Nodes (Get-Tree EX '10-save-print-footer') -Visual $noVis
Assert-Equal 'EX10 save menu open' 'verdict' $a.Verdict 'STOP'
Assert-Equal 'EX10 save menu open' 'save-or-share menu detected' (Test-Overlay $a 'Menu (Save-or-share)') 'True'

$a = Invoke-LocatorV2Analysis -Nodes (Get-Tree EX '03-sale-invoices-list') -Visual $noVis
Assert-Equal 'EX03 invoice list' 'verdict' $a.Verdict 'NO-MODULE'

# ---------- full-audit masked trees ----------
$a = Invoke-LocatorV2Analysis -Nodes (Get-Tree FA '00-current') -Visual $noVis
Assert-Equal 'FA00 sale blank' 'active module' (Get-Active $a) 'Sale'
Assert-Equal 'FA00 sale blank' 'module verdict' (Get-ModVerdict $a 'Sale') 'READY (read-only verification)'

$a = Invoke-LocatorV2Analysis -Nodes (Get-Tree FA '91-purchase-form-empty') -Visual $noVis
Assert-Equal 'FA91 purchase' 'active module' (Get-Active $a) 'Purchase'
Assert-Equal 'FA91 purchase' 'module verdict' (Get-ModVerdict $a 'Purchase') 'READY (read-only verification)'
foreach ($k in 'billNumber', 'billDate', 'uploadBill', 'paymentType', 'row1.taxAmount') { Assert-Equal 'FA91 purchase' ($k + ' status') (Get-Status $a 'Purchase' $k) 'FOUND' }
Assert-Equal 'FA91 purchase' 'coach-mark detected' (Test-Overlay $a 'Onboarding*') 'True'
Assert-Equal 'FA91 purchase' 'Sale NOT matched' (@($a.Modules | Where-Object { $_.Module -eq 'Sale' }).Count) '0'

$a = Invoke-LocatorV2Analysis -Nodes (Get-Tree FA '92-payment-in-form-empty') -Visual $noVis
Assert-Equal 'FA92 payment-in' 'active module' (Get-Active $a) 'PaymentIn'
foreach ($k in 'partyField', 'paymentType', 'receiptNo', 'date', 'amount', 'save', 'firmSelector') { Assert-Equal 'FA92 payment-in' ($k + ' status') (Get-Status $a 'PaymentIn' $k) 'FOUND' }
Assert-Equal 'FA92 payment-in' 'date id volatile' (Get-Field $a 'PaymentIn' 'date' 'IdReliability') 'volatile'
Assert-Equal 'FA92 payment-in' 'PaymentOut NOT matched' (@($a.Modules | Where-Object { $_.Module -eq 'PaymentOut' }).Count) '0'

$a = Invoke-LocatorV2Analysis -Nodes (Get-Tree FA '94-expense-form-empty') -Visual $noVis
Assert-Equal 'FA94 expense' 'active module' (Get-Active $a) 'Expense'
Assert-Equal 'FA94 expense' 'module verdict' (Get-ModVerdict $a 'Expense') 'READY (read-only verification)'
foreach ($k in 'gstSwitch', 'category', 'expenseNo', 'date', 'row0.item', 'row1.amount', 'total', 'save') { Assert-Equal 'FA94 expense' ($k + ' status') (Get-Status $a 'Expense' $k) 'FOUND' }

$a = Invoke-LocatorV2Analysis -Nodes (Get-Tree FA '20-add-party-dialog-empty') -Visual $noVis
Assert-Equal 'FA20 add party' 'active module' (Get-Active $a) 'AddParty'
Assert-Equal 'FA20 add party' 'module verdict' (Get-ModVerdict $a 'AddParty') 'READY (read-only verification)'
foreach ($k in 'partyName', 'gstin', 'phoneNo', 'gstType', 'state', 'email', 'billingAddress', 'tabCredit', 'save', 'close') { Assert-Equal 'FA20 add party' ($k + ' status') (Get-Status $a 'AddParty' $k) 'FOUND' }
Assert-Equal 'FA20 add party' 'partySettings policy' (Get-Field $a 'AddParty' 'partySettings' 'ActionPolicy') 'DENY (changes configuration)'

$a = Invoke-LocatorV2Analysis -Nodes (Get-Tree FA '95-add-item-form-empty') -Visual $noVis
Assert-Equal 'FA95 add item' 'active module' (Get-Active $a) 'AddItem'
Assert-Equal 'FA95 add item' 'module verdict' (Get-ModVerdict $a 'AddItem') 'READY (read-only verification)'
foreach ($k in 'itemName', 'itemHSN', 'category', 'itemCode', 'salePrice', 'purchasePrice', 'taxRate', 'tabStock', 'save', 'close') { Assert-Equal 'FA95 add item' ($k + ' status') (Get-Status $a 'AddItem' $k) 'FOUND' }
Assert-Equal 'FA95 add item' 'openingQty (stock tab) status' (Get-Status $a 'AddItem' 'openingQty') 'NOT-PRESENT'
Assert-Equal 'FA95 add item' 'save disabled' (Get-Field $a 'AddItem' 'save' 'Enabled') 'False'

$a = Invoke-LocatorV2Analysis -Nodes (Get-Tree FA '96-stock-adjustment-dialog-empty') -Visual $noVis
Assert-Equal 'FA96 stock adjustment' 'active module' (Get-Active $a) 'StockAdjustment'
Assert-Equal 'FA96 stock adjustment' 'module verdict' (Get-ModVerdict $a 'StockAdjustment') 'READY (read-only verification)'
foreach ($k in 'addReduceToggle', 'itemName', 'adjustmentDate', 'totalQty', 'atPrice', 'details', 'save', 'close') { Assert-Equal 'FA96 stock adjustment' ($k + ' status') (Get-Status $a 'StockAdjustment' $k) 'FOUND' }

# ---------- dialogs / overlays ----------
$a = Invoke-LocatorV2Analysis -Nodes (Get-Tree FA '90-close-sale-confirm-dialog') -Visual $noVis
Assert-Equal 'FA90 close-sale confirm' 'MUI confirm detected' (Test-Overlay $a 'ConfirmDialog (MUI)') 'True'
Assert-Equal 'FA90 close-sale confirm' 'verdict' $a.Verdict 'STOP'
Assert-Equal 'FA90 close-sale confirm' 'Sale module blocked' (Get-ModVerdict $a 'Sale') 'BLOCKED'

$a = Invoke-LocatorV2Analysis -Nodes (Get-Tree FA '93-vyapar-style-discard-dialog') -Visual $noVis
Assert-Equal 'FA93 shell confirm (exposed)' 'shell confirm detected' (Test-Overlay $a 'ConfirmDialog (Vyapar shell)') 'True'
Assert-Equal 'FA93 shell confirm (exposed)' 'verdict' $a.Verdict 'STOP'

$a = Invoke-LocatorV2Analysis -Nodes (Get-Tree FA '03-pos-shortcuts-reference') -Visual $noVis
Assert-Equal 'FA03 POS dialog (not exposed)' 'unknown dialog detected' (Test-Overlay $a 'UNKNOWN dialog*') 'True'
Assert-Equal 'FA03 POS dialog (not exposed)' 'verdict' $a.Verdict 'STOP'

$a = Invoke-LocatorV2Analysis -Nodes (Get-Tree FA '80-open-anything-palette') -Visual $noVis
Assert-Equal 'FA80 palette' 'palette detected' (Test-Overlay $a 'Open Anything palette') 'True'
$a = Invoke-LocatorV2Analysis -Nodes (Get-Tree FA '42-report-excel-options-dialog') -Visual $noVis
Assert-Equal 'FA42 report options' 'report dialog detected' (Test-Overlay $a 'Report export options dialog') 'True'
$a = Invoke-LocatorV2Analysis -Nodes (Get-Tree FA '22-party-txn-row-context-menu') -Visual $noVis
Assert-Equal 'FA22 row context menu' 'menu detected' (Test-Overlay $a '*enu*') 'True'
$a = Invoke-LocatorV2Analysis -Nodes (Get-Tree FA '10-home-dashboard') -Visual $noVis
Assert-Equal 'FA10 home' 'verdict' $a.Verdict 'NO-MODULE'
Assert-Equal 'FA10 home' 'blocking overlays' (@($a.Overlays | Where-Object { $_.Blocking }).Count) '0'

$a = Invoke-LocatorV2Analysis -Nodes (Import-SavedTree -Path (Join-Path $PSScriptRoot 'fixtures\live-2026-11-24-empty-webcontent.json')) -Visual $noVis
Assert-Equal 'LIVE empty web content' 'verdict' $a.Verdict 'STOP'
Assert-Equal 'LIVE empty web content' 'not-exposed decision' (@($a.Decisions | Where-Object { $_ -like '*not exposed to UI Automation*' }).Count) '1'

$a = Invoke-LocatorV2Analysis -Nodes (Get-Tree FA '61-settings-transaction') -Visual $noVis
Assert-Equal 'FA61 settings' 'settings screen detected' (Test-Overlay $a 'Settings screen*') 'True'
Assert-Equal 'FA61 settings' 'verdict' $a.Verdict 'STOP'

# privacy: once a party is chosen the tab (and its close button) carry the PARTY name - must be masked (exp2 finding)
Assert-Equal 'PRIVACY tab label' 'party-named close button masked' ((Protect-Text -Text 'Close transaction tab to somecustomer') -like '<masked*') 'True'
Assert-Equal 'PRIVACY tab label' 'generic close button kept' (Protect-Text -Text 'Close transaction tab to Sale #1') 'Close transaction tab to Sale #1'

# ---------- visual fallback ----------
if ($ImageDir) {
    $modal = 'z589py bevsc4 wn5lbm l9w0n2 fydl9b 5ktz0d gk61z9 o5aej7 jvj6j2 adv5j0 i1md17 vaap0g 1mfdnj j17dkh' -split ' '
    $shell = 'gzciju uptv0w fydl9b' -split ' '
    $normal = 'qopdzj nfo3gr mgkssg uj1e5y zfb5wl 2361g3 oatvu2 ilp40j hvt0kr cr1hkn z2z16b jvzj80 sypgba szgv4r ym1rw0 g6d56e 366kko 8l321z ui7npy sux4tt 2tx7zf fvmv8l ibcdkh 1ils20 kheqt3 a0bo8x h5aezo bb4i9w c161ol jbdn2k lb7pcm 9hiqnu' -split ' '
    foreach ($t in ($modal + $normal | Select-Object -Unique)) {
        $v = Get-Visual $t; if (-not $v) { $script:skip++; continue }
        Assert-Equal ('IMG ' + $t) 'overlay likely' $v.OverlayLikely ($modal -contains $t)
        Assert-Equal ('IMG ' + $t) 'shell dialog likely' $v.ShellDialogLikely ($shell -contains $t)
    }
    foreach ($t in 'gzciju', 'uptv0w') { $v = Get-Visual $t; if ($v) { Assert-Equal ('IMG ' + $t) 'shell dialog likely' $v.ShellDialogLikely 'True' } }
    # combined: UIA misses the dialog, the screenshot catches it
    $v = Get-Visual 'gzciju'
    if ($v) {
        $a = Invoke-LocatorV2Analysis -Nodes (Get-Tree FA '01-discard-confirm-dialog') -Visual $v
        Assert-Equal 'FA01+IMG hidden shell dialog' 'verdict' $a.Verdict 'STOP'
        Assert-Equal 'FA01+IMG hidden shell dialog' 'visual-only STOP decision' (@($a.Decisions | Where-Object { $_ -like '*does NOT expose*' }).Count) '1'
    }
    $v = Get-Visual 'fydl9b'
    if ($v) { $a = Invoke-LocatorV2Analysis -Nodes (Get-Tree FA '93-vyapar-style-discard-dialog') -Visual $v
        Assert-Equal 'FA93+IMG shell dialog both' 'consistent decision' (@($a.Decisions | Where-Object { $_ -like 'OK: confirm dialog seen by both*' }).Count) '1' }
    $v = Get-Visual 'qopdzj'
    if ($v) { $a = Invoke-LocatorV2Analysis -Nodes (Get-Tree FA '10-home-dashboard') -Visual $v
        Assert-Equal 'FA10+IMG home' 'verdict' $a.Verdict 'NO-MODULE' }
    $v = Get-Visual '5ktz0d'
    if ($v) { $a = Invoke-LocatorV2Analysis -Nodes (Get-Tree FA '96-stock-adjustment-dialog-empty') -Visual $v
        Assert-Equal 'FA96+IMG stock adjustment' 'overlay explained' (@($a.Decisions | Where-Object { $_ -like 'OK: dimmed overlay explained*' }).Count) '1'
        Assert-Equal 'FA96+IMG stock adjustment' 'verdict' $a.Verdict 'READY (read-only verification)' }
} else { $log.Add('SKIP visual tests: -ImageDir not given'); $script:skip++ }

$sum = ('TOTAL: ' + $script:pass + ' passed, ' + $script:fail + ' failed, ' + $script:skip + ' skipped')
$log.Add($sum)
Write-Utf8File -Path (Join-Path $out 'test-results.txt') -Text ($log -join "`r`n")
Write-Host $sum; Write-Host ('Details: ' + $out)
if ($script:fail -gt 0) { exit 1 }
exit 0
