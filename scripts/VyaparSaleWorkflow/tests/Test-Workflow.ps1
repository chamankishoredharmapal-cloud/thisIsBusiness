# Test-Workflow.ps1 - offline tests for VyaparSaleWorkflow (no Vyapar, no input).
# Base data = the PASSING live experiment (experiments/exp2-automated-sale/evidence), replayed through the fake
# adapter as a regression test. Failure cases are derived from it. Writes tests\results\latest.json.
param([string]$Exp2Evidence = 'E:\vyaparDOC\experiments\exp2-automated-sale\evidence')
$ErrorActionPreference = 'Stop'
$pkg = Split-Path -Parent $PSScriptRoot
. (Join-Path $pkg 'VyaparSaleWorkflow.ps1')
$resDir = Join-Path $PSScriptRoot 'results'; New-Item -ItemType Directory -Force -Path $resDir | Out-Null
$kill = Join-Path $resDir 'test-kill.txt'; [System.IO.File]::WriteAllText($kill, '')
$cases = New-Object System.Collections.Generic.List[object]
function Add-Case { param([string]$Name, [string]$What, $Actual, $Expected)
    $ok = ([string]$Actual -eq [string]$Expected); $cases.Add([pscustomobject]@{ name = $Name; check = $What; expected = [string]$Expected; actual = [string]$Actual; passed = $ok })
    if (-not $ok) { Write-Host ('FAIL ' + $Name + ' / ' + $What + ' expected=' + $Expected + ' actual=' + $Actual) -ForegroundColor Red } }

# ---- base observations from the live PASS run (names replaced by synthetic test names) ----
$rep = @{ '<party len=7>' = 'Test Customer'; '<party len=6>' = 'Test Firm' }
function Get-Base { param([string]$Step) return (Get-ObservationFromProbeJson -Path (Join-Path $Exp2Evidence ($Step + '.json')) -Replace $rep) }
function Copy-Obs { param($O) return (ConvertFrom-Json -InputObject (ConvertTo-Json -InputObject $O -Depth 8)) }
$S0 = Get-Base 'S0-home'; $S1 = Get-Base 'S1-sale-opened'; $S3a = Get-Base 'S3a-customer-typed'; $S3b = Get-Base 'S3b-customer-selected'
$S4c = Get-Base 'S4c-item-suggestions'; $S4d = Get-Base 'S4d-item-selected'; $S5b = Get-Base 'S5b-qty-entered'
function New-Sugg { param([string]$First, [string]$Rest = '', [int]$I = 0) $t = $First; if ($Rest) { $t = $First + ' | ' + $Rest }
    $s = [pscustomobject]@{ AutomationId = ('react-autowhatever-1-section-0-item-' + $I); Name = ($t -replace ' \| ', ' '); FirstText = $First; Texts = $t; IsAddRow = $false; Rect = @(0, 0, 10, 10) }
    $s.IsAddRow = Test-IsAddRow $s; return $s }
function Set-Field { param($O, [string]$Key, [string]$Value) foreach ($f in $O.Fields) { if ($f.Key -eq $Key) { $f.Value = $Value } }; return $O }
function New-Wf { param([object[]]$Obs, [string[]]$Fail = @(), [hashtable]$Cfg = @{}, [int[]]$Auto = @())
    $c = @{ KillFile = $kill; UseScrollLock = $false; MaxPolls = 3; PollMs = 0; TimeoutSec = 5 }; foreach ($k in $Cfg.Keys) { $c[$k] = $Cfg[$k] }
    return (New-SaleWorkflow -Adapter (New-FakeAdapter -Observations $Obs -FailActions $Fail -AutoAdvance $Auto) -Config $c) }
function Get-LastCode { param($Wf) return $Wf.Results[$Wf.Results.Count - 1].code }
function Test-NoSuggestionInvoke { param($Wf) return (@($Wf.Adapter.Calls | Where-Object { $_ -like 'invoke react-autowhatever*' -or $_ -like 'enter *' -or $_ -like 'key DOWN*' }).Count) }
function Set-Hl { param($O, [int]$Index) $c = Copy-Obs $O; foreach ($s in $c.Suggestions) { $s.Highlighted = ([string]$s.AutomationId -like ('*-item-' + $Index)) }; return $c }
$S3aH0 = Set-Hl $S3a 0; $S3aH1 = Set-Hl $S3a 1; $S4cH0 = Set-Hl $S4c 0; $S4cH1 = Set-Hl $S4c 1
$custSeq = @($S0, $S1, $S3a, $S3aH0, $S3aH1, $S3b); $itemSel = @($S4c, $S4cH0, $S4cH1, $S4d)
$passSeq = $custSeq + $itemSel + @($S5b)

# ===== PASS: replay of the live experiment =====
$wf = New-Wf -Obs $passSeq
$st = Invoke-SaleDraft -Wf $wf -Customer 'Test Customer' -Item 'Sample Item' -Quantity 2 -ExpectedRate 100
Add-Case 'PASS replay' 'final state' $st 'READY_FOR_APPROVAL'
Add-Case 'PASS replay' 'customer verified' ($wf.Results | Where-Object { $_.operation -eq 'select_existing_customer' }).verified 'True'
Add-Case 'PASS replay' 'item selected (canonical)' ($wf.Results | Where-Object { $_.operation -eq 'select_existing_item' }).selected 'Sample Item'
Add-Case 'PASS replay' 'qty read-back' ($wf.Results | Where-Object { $_.operation -eq 'set_quantity' }).selected '2'
$tot = ($wf.Results | Where-Object { $_.operation -eq 'verify_total' })
Add-Case 'PASS replay' 'expected total' $tot.data.ExpectedTotal '200'
Add-Case 'PASS replay' 'vyapar total' $tot.data.VyaparTotal '200'
Add-Case 'PASS replay' 'adapter calls' ($wf.Adapter.Calls -join ',') 'invoke TXN_TYPE_SALE,typetext salePurchasePartyDropdown,key DOWN salePurchasePartyDropdown,key DOWN salePurchasePartyDropdown,enter react-autowhatever-1-section-0-item-1,typetext salePurchaseItemDropdown0,key DOWN salePurchaseItemDropdown0,key DOWN salePurchaseItemDropdown0,enter react-autowhatever-1-section-0-item-1,typetext qty0'
Add-Case 'PASS replay' 'state path' (($wf.Transitions | ForEach-Object { $_.To }) -join '>') 'SALE_OPEN>CUSTOMER_SELECTED>ITEM_SELECTED>LINES_VALIDATED>TOTAL_VERIFIED>READY_FOR_APPROVAL'
Add-Case 'PASS replay' 'text entered by keyboard (evidence-based)' $wf.UsedKeyboard 'True'
Add-Case 'PASS replay' 'no UIA value set used' (@($wf.Adapter.Calls | Where-Object { $_ -like 'settext*' }).Count) '0'

# ===== FAIL keyboard focus problem -> stop, no further input =====
$wf = New-Wf -Obs $passSeq -Fail @('typetext')
$null = Invoke-SaleDraft -Wf $wf -Customer 'Test Customer' -Item 'Sample Item' -Quantity 2 -ExpectedRate 100
Add-Case 'FAIL focus mismatch while typing' 'code' (Get-LastCode $wf) 'FOCUS_MISMATCH'
Add-Case 'FAIL focus mismatch while typing' 'calls' ($wf.Adapter.Calls -join ',') 'invoke TXN_TYPE_SALE,typetext salePurchasePartyDropdown'
# ===== FAIL typed but Vyapar shows no list (stuck field, live finding 5) =====
$o = Copy-Obs $S3a; $o.Suggestions = @(); $o.Overlays = @()
$wf = New-Wf -Obs @($S0, $S1, $o); $null = Invoke-SaleDraft -Wf $wf -Customer 'Test Customer' -Item 'Sample Item' -Quantity 2
Add-Case 'FAIL no suggestion list after typing' 'code' (Get-LastCode $wf) 'NO_SUGGESTIONS'
# ===== input gate: UIA value set refused on autosuggest fields (live finding 5) =====
$e = ''; try { Set-WfValue -Wf (New-Wf -Obs @($S0)) -Ctx @{} -AutomationId 'salePurchasePartyDropdown' -Text 'x' } catch { $e = $_.Exception.Message }
Add-Case 'INPUT GATE' 'UIA value set on customer field refused' ($e -like 'INPUT_DENIED*autosuggest*') 'True'

# ===== FAIL ambiguous customer (DOD vs DOD sarees) =====
$o = Copy-Obs $S3a; $o = Set-Field $o 'partyField' 'DOD'; $o.Suggestions = @((New-Sugg 'Add Party' 'Party Balance' 0), (New-Sugg 'DOD' '10' 1), (New-Sugg 'DOD sarees' '20' 2))
$wf = New-Wf -Obs @($S0, $S1, $o)
$null = Invoke-SaleDraft -Wf $wf -Customer 'DOD' -Item 'Sample Item' -Quantity 2
Add-Case 'FAIL ambiguous customer (prefix)' 'code' (Get-LastCode $wf) 'AMBIGUOUS_MATCH'
Add-Case 'FAIL ambiguous customer (prefix)' 'state' $wf.State 'FAILED'
Add-Case 'FAIL ambiguous customer (prefix)' 'suggestion clicked' (Test-NoSuggestionInvoke $wf) '0'
$o = Copy-Obs $S3a; $o.Suggestions = @((New-Sugg 'Add Party' '' 0), (New-Sugg 'Test Customer' '5' 1), (New-Sugg 'Test Customer' '7' 2))
$wf = New-Wf -Obs @($S0, $S1, $o); $null = Invoke-SaleDraft -Wf $wf -Customer 'Test Customer' -Item 'x' -Quantity 1
Add-Case 'FAIL ambiguous customer (duplicate)' 'code' (Get-LastCode $wf) 'AMBIGUOUS_MATCH'
Add-Case 'FAIL ambiguous customer (duplicate)' 'suggestion clicked' (Test-NoSuggestionInvoke $wf) '0'

# ===== FAIL ambiguous item =====
$o = Copy-Obs $S4c; $o.Suggestions = @((New-Sugg 'Add Item' 'SALE PRICE' 0), (New-Sugg 'Sample Item' '100' 1), (New-Sugg 'Sample Item XL' '150' 2))
$wf = New-Wf -Obs ($custSeq + @($o)); $null = Invoke-SaleDraft -Wf $wf -Customer 'Test Customer' -Item 'Sample Item' -Quantity 2
Add-Case 'FAIL ambiguous item' 'code' (Get-LastCode $wf) 'AMBIGUOUS_MATCH'
Add-Case 'FAIL ambiguous item' 'rows selected (customer only)' (@($wf.Adapter.Calls | Where-Object { $_ -like 'enter*' -or $_ -like 'invoke react*' }).Count) '1'

# ===== FAIL only "+ Add Party" =====
$o = Copy-Obs $S3a; $o = Set-Field $o 'partyField' 'Unknown Person'; $o.Suggestions = @((New-Sugg 'Add Party' 'Party Balance' 0))
$wf = New-Wf -Obs @($S0, $S1, $o); $null = Invoke-SaleDraft -Wf $wf -Customer 'Unknown Person' -Item 'x' -Quantity 1
Add-Case 'FAIL only Add Party' 'code' (Get-LastCode $wf) 'NO_VALID_CUSTOMER'
Add-Case 'FAIL only Add Party' 'reason' ($wf.Results[$wf.Results.Count - 1].detail) 'only "Add ..." rows or no suggestions'
Add-Case 'FAIL only Add Party' 'suggestion clicked' (Test-NoSuggestionInvoke $wf) '0'

# ===== FAIL only "+ Add Item" =====
$o = Copy-Obs $S4c; $o = Set-Field $o 'row0.item' 'Unknown Item'; $o.Suggestions = @((New-Sugg 'Add Item' 'SALE PRICE | PURCHASE PRICE' 0))
$wf = New-Wf -Obs ($custSeq + @($o)); $null = Invoke-SaleDraft -Wf $wf -Customer 'Test Customer' -Item 'Unknown Item' -Quantity 1
Add-Case 'FAIL only Add Item' 'code' (Get-LastCode $wf) 'NO_VALID_ITEM'
Add-Case 'FAIL only Add Item' 'reason' ($wf.Results[$wf.Results.Count - 1].detail) 'only "Add ..." rows or no suggestions'
Add-Case 'FAIL only Add Item' 'rows selected (customer only)' (@($wf.Adapter.Calls | Where-Object { $_ -like 'enter*' -or $_ -like 'invoke react*' }).Count) '1'

# ===== FAIL calculation mismatch (total) and (line) =====
$o = Copy-Obs $S5b; $o = Set-Field $o 'total' '210'
$wf = New-Wf -Obs ($custSeq + $itemSel + @($o)); $null = Invoke-SaleDraft -Wf $wf -Customer 'Test Customer' -Item 'Sample Item' -Quantity 2
Add-Case 'FAIL calc mismatch (total)' 'code' (Get-LastCode $wf) 'CALCULATION_MISMATCH'
Add-Case 'FAIL calc mismatch (total)' 'stopped before approval' $wf.State 'FAILED'
$o = Copy-Obs $S5b; $o = Set-Field $o 'row0.amount' '190'
$wf = New-Wf -Obs ($custSeq + $itemSel + @($o)); $null = Invoke-SaleDraft -Wf $wf -Customer 'Test Customer' -Item 'Sample Item' -Quantity 2
Add-Case 'FAIL calc mismatch (line)' 'code' (Get-LastCode $wf) 'CALCULATION_MISMATCH'
Add-Case 'FAIL calc mismatch (line)' 'operation' $wf.Results[$wf.Results.Count - 1].operation 'validate_lines'
$wf = New-Wf -Obs $passSeq; $null = Invoke-SaleDraft -Wf $wf -Customer 'Test Customer' -Item 'Sample Item' -Quantity 2 -ExpectedRate 120
Add-Case 'FAIL rate mismatch' 'code' (Get-LastCode $wf) 'RATE_MISMATCH'

# ===== FAIL unexpected dialog / navigation / tree / foreground =====
$o = Copy-Obs $S1; $o.Overlays = @('ConfirmDialog (MUI) :: Close Sale')
$wf = New-Wf -Obs @($S0, $o); $null = Invoke-SaleDraft -Wf $wf -Customer 'Test Customer' -Item 'Sample Item' -Quantity 2
Add-Case 'FAIL unexpected dialog (confirm)' 'code' (Get-LastCode $wf) 'UNEXPECTED_DIALOG'
Add-Case 'FAIL unexpected dialog (confirm)' 'calls after dialog' ($wf.Adapter.Calls -join ',') 'invoke TXN_TYPE_SALE'
$o = Copy-Obs $S3b; $o.Overlays = @('Menu (Save-or-share) :: items=5')
$wf = New-Wf -Obs @($S0, $S1, $S3a, $S3aH0, $S3aH1, $o); $null = Invoke-SaleDraft -Wf $wf -Customer 'Test Customer' -Item 'Sample Item' -Quantity 2
Add-Case 'FAIL Save/Share menu' 'code' (Get-LastCode $wf) 'UNEXPECTED_DIALOG'
$o = Copy-Obs $S3b; $o.Modules = @('Sale', 'AddParty')
$wf = New-Wf -Obs @($S0, $S1, $S3a, $S3aH0, $S3aH1, $o); $null = Invoke-SaleDraft -Wf $wf -Customer 'Test Customer' -Item 'Sample Item' -Quantity 2
Add-Case 'FAIL Add Party opened' 'code' (Get-LastCode $wf) 'UNEXPECTED_DIALOG'
$o = Copy-Obs $S4d; $o.Modules = @('Sale', 'AddItem')
$wf = New-Wf -Obs ($custSeq + @($S4c, $S4cH0, $S4cH1, $o)); $null = Invoke-SaleDraft -Wf $wf -Customer 'Test Customer' -Item 'Sample Item' -Quantity 2
Add-Case 'FAIL Add Item opened' 'code' (Get-LastCode $wf) 'UNEXPECTED_DIALOG'
$o = Copy-Obs $S3b; $o.Decisions = @('STOP: visual check sees a Vyapar confirm dialog (red Ok + Cancel) that UI Automation does NOT expose.')
$wf = New-Wf -Obs @($S0, $S1, $S3a, $S3aH0, $S3aH1, $o); $null = Invoke-SaleDraft -Wf $wf -Customer 'Test Customer' -Item 'Sample Item' -Quantity 2
Add-Case 'FAIL hidden dialog (visual)' 'code' (Get-LastCode $wf) 'UNEXPECTED_DIALOG'
$o = Copy-Obs $S3b; $o.ActiveModule = 'Purchase'; $o.Modules = @('Purchase')
$wf = New-Wf -Obs @($S0, $S1, $S3a, $S3aH0, $S3aH1, $o); $null = Invoke-SaleDraft -Wf $wf -Customer 'Test Customer' -Item 'Sample Item' -Quantity 2
Add-Case 'FAIL unexpected navigation' 'code' (Get-LastCode $wf) 'UNEXPECTED_NAVIGATION'
$o = Copy-Obs $S1; $o.Nodes = 14
$wf = New-Wf -Obs @($S0, $o); $null = Invoke-SaleDraft -Wf $wf -Customer 'Test Customer' -Item 'Sample Item' -Quantity 2
Add-Case 'FAIL UIA tree disappears' 'code' (Get-LastCode $wf) 'UIA_TREE_LOST'
$o = Copy-Obs $S1; $o.Windows = @('TARGET main window Chrome_WidgetWin_1', 'UNEXPECTED native dialog (e.g. Save/Open/print) owned by Vyapar #32770')
$wf = New-Wf -Obs @($S0, $o); $null = Invoke-SaleDraft -Wf $wf -Customer 'Test Customer' -Item 'Sample Item' -Quantity 2
Add-Case 'FAIL print/native dialog window' 'code' (Get-LastCode $wf) 'UNEXPECTED_DIALOG'
$wfk = New-Wf -Obs @($S1); $wfk.UsedKeyboard = $true; $o = Copy-Obs $S1; $o.VyaparInFront = $false
Add-Case 'FAIL foreground changed' 'code' (Test-ObservationSafe -Wf $wfk -Obs $o -Phase 'form').Code 'FOREGROUND_CHANGED'
$wf = New-Wf -Obs @($S3b); $null = Invoke-SaleDraft -Wf $wf -Customer 'Test Customer' -Item 'Sample Item' -Quantity 2
Add-Case 'FAIL non-blank form already open' 'code' (Get-LastCode $wf) 'PRECONDITION_FAILED'
Add-Case 'FAIL non-blank form already open' 'no input sent' $wf.Adapter.Calls.Count '0'
# live finding 1: an already-open BLANK Sale form is adopted without input
$wf = New-Wf -Obs (@($S1, $S3a, $S3aH0, $S3aH1, $S3b) + $itemSel + @($S5b)); $st = Invoke-SaleDraft -Wf $wf -Customer 'Test Customer' -Item 'Sample Item' -Quantity 2
Add-Case 'ADOPT blank Sale form' 'final state' $st 'READY_FOR_APPROVAL'
Add-Case 'ADOPT blank Sale form' 'open method' (($wf.Results | Where-Object { $_.operation -eq 'open_sale' }).method -like 'adopted*') 'True'
# live finding 2: transient sparse tree right after opening Sale (31 nodes) must not abort
$t1 = Copy-Obs $S1; $t1.Nodes = 31
$wf = New-Wf -Obs (@($S0, $t1, $S1, $S3a, $S3aH0, $S3aH1, $S3b) + $itemSel + @($S5b)) -Auto @(1); $st = Invoke-SaleDraft -Wf $wf -Customer 'Test Customer' -Item 'Sample Item' -Quantity 2
Add-Case 'TRANSIENT sparse tree' 'final state' $st 'READY_FOR_APPROVAL'
# live finding 3: new Sale form opens the UNFILTERED customer list by itself (focus in Customer)
$auto = Copy-Obs $S1; $auto.Focus = 'salePurchasePartyDropdown'; $auto.Overlays = @('Suggestion list (autosuggest) open :: suggestions=2'); $auto.Suggestions = @((New-Sugg 'Add Party' 'Party Balance' 0), (New-Sugg 'Other Party' '50' 1))
$wf = New-Wf -Obs (@($S0, $auto, $S3a, $S3aH0, $S3aH1, $S3b) + $itemSel + @($S5b)); $st = Invoke-SaleDraft -Wf $wf -Customer 'Test Customer' -Item 'Sample Item' -Quantity 2
Add-Case 'AUTO-OPEN customer list' 'final state' $st 'READY_FOR_APPROVAL'
$wf = New-Wf -Obs @($S0, $auto, $auto) -Cfg @{ AllowKeyboardFallback = $false }; $null = Invoke-SaleDraft -Wf $wf -Customer 'Test Customer' -Item 'Sample Item' -Quantity 2
Add-Case 'AUTO-OPEN list not used as result' 'code' (Get-LastCode $wf) 'READBACK_MISMATCH'
Add-Case 'AUTO-OPEN list not used as result' 'suggestion clicked' (Test-NoSuggestionInvoke $wf) '0'
$noFocus = Copy-Obs $auto; $noFocus.Focus = 'qty0'
Add-Case 'LIST without owning focus' 'guard code' (Test-ObservationSafe -Wf (New-Wf -Obs @($S0)) -Obs $noFocus -Phase 'form').Code 'UNEXPECTED_DIALOG'
# unstable (still filtering) list must not be acted on
$var = @(); for ($i = 0; $i -lt 9; $i++) { $v = Copy-Obs $S3a; $v.Suggestions = @((New-Sugg 'Add Party' '' 0), (New-Sugg 'Test Customer' ([string]$i) 1), (New-Sugg ('Other ' + $i) '' 2)); $var += $v }
$wf = New-Wf -Obs (@($S0, $S1) + $var) -Auto @(2, 3, 4, 5, 6, 7, 8, 9) -Cfg @{ MaxPolls = 3 }; $null = Invoke-SaleDraft -Wf $wf -Customer 'Test Customer' -Item 'Sample Item' -Quantity 2
Add-Case 'UNSTABLE suggestion list' 'code' (Get-LastCode $wf) 'SUGGESTIONS_UNSTABLE'
Add-Case 'UNSTABLE suggestion list' 'suggestion clicked' (Test-NoSuggestionInvoke $wf) '0'
$wf = New-Wf -Obs @($S0, $S1, $S3a, $S3aH0, $S3aH1, $S3aH1); $null = Invoke-SaleDraft -Wf $wf -Customer 'Test Customer' -Item 'Sample Item' -Quantity 2
Add-Case 'FAIL selection not confirmed after Enter' 'code' (Get-LastCode $wf) 'SELECTION_NOT_CONFIRMED'
# highlight stays on the "+ Add Party" row: Enter must never be sent
$wf = New-Wf -Obs @($S0, $S1, $S3a, $S3aH0, $S3aH0, $S3aH0, $S3aH0, $S3aH0); $null = Invoke-SaleDraft -Wf $wf -Customer 'Test Customer' -Item 'Sample Item' -Quantity 2
Add-Case 'FAIL highlight stuck on Add Party' 'code' (Get-LastCode $wf) 'HIGHLIGHT_NOT_REACHED'
Add-Case 'FAIL highlight stuck on Add Party' 'enter sent' (@($wf.Adapter.Calls | Where-Object { $_ -like 'enter*' }).Count) '0'
# two rows highlighted at once: stop
$two = Copy-Obs $S3a; foreach ($s in $two.Suggestions) { $s.Highlighted = $true }
$wf = New-Wf -Obs @($S0, $S1, $S3a, $two); $null = Invoke-SaleDraft -Wf $wf -Customer 'Test Customer' -Item 'Sample Item' -Quantity 2
Add-Case 'FAIL two highlighted rows' 'code' (Get-LastCode $wf) 'AMBIGUOUS_MATCH'
Add-Case 'FAIL two highlighted rows' 'enter sent' (@($wf.Adapter.Calls | Where-Object { $_ -like 'enter*' }).Count) '0'
foreach ($t in @(@('90-close-sale-confirm-dialog', 'UNEXPECTED_DIALOG'), @('22-party-txn-row-context-menu', 'UNEXPECTED_DIALOG'), @('03-pos-shortcuts-reference', 'UNEXPECTED_DIALOG'), @('20-add-party-dialog-empty', 'UNEXPECTED_DIALOG'), @('95-add-item-form-empty', 'UNEXPECTED_DIALOG'))) {
    $ot = Get-ObservationFromTree -Path ('E:\vyaparDOC\full-audit\ui-trees\' + $t[0] + '\tree-masked.json')
    Add-Case ('REAL TREE ' + $t[0]) 'guard code' (Test-ObservationSafe -Wf (New-Wf -Obs @($S0)) -Obs $ot -Phase 'form').Code $t[1]
}

# live finding 6: never send a second open action (ALT+S after a slow Invoke produced a discard prompt)
$wf = New-Wf -Obs @($S0, $S0); $null = Invoke-SaleDraft -Wf $wf -Customer 'Test Customer' -Item 'Sample Item' -Quantity 2
Add-Case 'OPEN slow / not recognised' 'code' (Get-LastCode $wf) 'SALE_NOT_OPENED'
Add-Case 'OPEN slow / not recognised' 'single open action' ($wf.Adapter.Calls -join ',') 'invoke TXN_TYPE_SALE'


# ===== emergency stop =====
[System.IO.File]::WriteAllText($kill, 'STOP')
$wf = New-Wf -Obs $passSeq; $null = Invoke-SaleDraft -Wf $wf -Customer 'Test Customer' -Item 'Sample Item' -Quantity 2
Add-Case 'KILL switch' 'code' (Get-LastCode $wf) 'KILL_SWITCH'
Add-Case 'KILL switch' 'state' $wf.State 'ABORTED'
Add-Case 'KILL switch' 'input sent' $wf.Adapter.Calls.Count '0'
[System.IO.File]::WriteAllText($kill, '')
$wf = New-Wf -Obs $passSeq
$null = Open-SaleForm -Wf $wf; [System.IO.File]::WriteAllText($kill, 'STOP'); $null = Select-SaleFirm -Wf $wf; $null = Select-ExistingCustomer -Wf $wf -Name 'Test Customer'
Add-Case 'KILL switch mid-run' 'state' $wf.State 'ABORTED'
Add-Case 'KILL switch mid-run' 'calls after stop' ($wf.Adapter.Calls -join ',') 'invoke TXN_TYPE_SALE'
[System.IO.File]::WriteAllText($kill, '')

# ===== state machine: SAVED unreachable =====
$wf = New-Wf -Obs @($S0); $err = ''
try { Set-WfState -Wf $wf -To 'SAVED' -Reason 'test' } catch { $err = $_.Exception.Message }
Add-Case 'STATE SAVED unreachable' 'Set-WfState SAVED throws' ($err -like 'SAFETY*') 'True'
$reach = @(); foreach ($v in (Get-WfTransitions).Values) { $reach += $v }
Add-Case 'STATE SAVED unreachable' 'no transition leads to SAVED' ($reach -contains 'SAVED') 'False'

# ===== input gate =====
$wf = New-Wf -Obs @($S0)
foreach ($d in @(@('submit', 'Save transaction'), @('submitSend', 'Save or share transaction'), @('generateEinvoice', 'Save or share transaction'), @('submitPrint', 'Print'), @('delete', 'Delete transaction'), @('react-autowhatever-1-section-0-item-0', 'Add Party Party Balance'), @('react-autowhatever-1-section-0-item-0', 'Add Item SALE PRICE'), @('qty0', 'Save'), @('someUnknownId', 'x'), @('btn-sale-form-add-row', 'Add a new invoice item'))) {
    $e = ''; try { Assert-InputAllowed -Wf $wf -AutomationId $d[0] -Name $d[1] -Purpose 'test' | Out-Null } catch { $e = $_.Exception.Message }
    Add-Case 'INPUT GATE deny' ($d[0] + ' / ' + $d[1]) ($e -like 'INPUT_DENIED*') 'True'
}
foreach ($d in @(@('qty0', ''), @('salePurchasePartyDropdown', 'Customer *'), @('TXN_TYPE_SALE', 'Add Sale from top navigation'), @('react-autowhatever-1-section-0-item-1', 'Sample Item 100 0'))) {
    $e = ''; try { Assert-InputAllowed -Wf $wf -AutomationId $d[0] -Name $d[1] -Purpose 'test' | Out-Null } catch { $e = $_.Exception.Message }
    Add-Case 'INPUT GATE allow' ($d[0]) $e ''
}

# pre-invoke row re-check (live finding 4: item rows expose column labels as Name)
Add-Case 'ROW RECHECK' 'item row: first text equals' (Test-RowTextMatches -Name 'Item name 100 0 Stock quantity' -FirstText 'Sample Item' -Expected 'Sample Item') 'True'
Add-Case 'ROW RECHECK' 'item row: different item refused' (Test-RowTextMatches -Name 'Item name 100 0 Stock quantity' -FirstText 'Sample Item XL' -Expected 'Sample Item') 'False'
Add-Case 'ROW RECHECK' 'customer row: name+balance' (Test-RowTextMatches -Name 'Test Customer 1000' -FirstText '' -Expected 'Test Customer') 'True'
Add-Case 'ROW RECHECK' 'customer row: longer name refused' (Test-RowTextMatches -Name 'Test Customers 1000' -FirstText '' -Expected 'Test Customer') 'False'

# ===== calculation layer =====
$e = Get-ExpectedLine -Qty 2 -Rate 100 -DiscountPercent 10 -DiscountAmount $null -TaxPercent 18
Add-Case 'CALC tax+discount' 'amount' $e.Amount '212.4'
Add-Case 'CALC tax+discount' 'tax' $e.Tax '32.4'
$e = Get-ExpectedLine -Qty 3 -Rate 33.33 -DiscountPercent $null -DiscountAmount 5 -TaxPercent 0
Add-Case 'CALC discount amount' 'amount' $e.Amount '94.99'
$t = Get-ExpectedTotal -LineAmounts @(212.4, 94.99) -RoundOffEnabled $true
Add-Case 'CALC round-off' 'total' $t.Total '307'
Add-Case 'CALC round-off' 'round-off' $t.RoundOff '-0.39'
Add-Case 'CALC tax parse' 'GST@18%' (Get-TaxPercent 'GST@18%') '18'
Add-Case 'CALC tax parse' 'NONE' (Get-TaxPercent 'NONE') '0'
Add-Case 'CALC tax parse' 'unknown text' ($null -eq (Get-TaxPercent 'Exempt-ish')) 'True'
$c = Resolve-SuggestionChoice -Suggestions @((New-Sugg 'DOD' '' 1), (New-Sugg 'DOD sarees' '' 2)) -Requested 'DOD sarees' -Kind 'CUSTOMER'
Add-Case 'SELECT longer exact name' 'code' $c.Code 'OK'

# ===== privacy =====
$secret = 'Zeta Traders'; $o = Copy-Obs $S3b
$o.TabTitle = $secret; $o.HeaderTexts = @($secret, 'BAL: 4321'); $o = Set-Field $o 'partyField' $secret; $o = Set-Field $o 'partyPhone' '9876543210'
foreach ($f in $o.Fields) { if ($f.Key -eq 'partyField') { $f.Name = ('Close transaction tab to ' + $secret) } }
$o.Suggestions = @((New-Sugg $secret '4321' 1))
$wf = New-Wf -Obs @($o); $wf.MaskTerms.Add($secret)
$res = New-OpResult -Operation 'select_existing_customer' -Success $true -Code 'OK' -Requested $secret -Selected $secret -Data (Get-PersistableObservation $o)
$json = ConvertTo-MaskedJson -Object ([pscustomobject]@{ r = $res; last = (Get-PersistableObservation $o) }) -MaskTerms @($wf.MaskTerms)
Add-Case 'PRIVACY' 'name absent (tab title, field value, suggestion, UIA Name, close button)' ($json -match [regex]::Escape($secret)) 'False'
Add-Case 'PRIVACY' 'balance absent' ($json -match '4321') 'False'
Add-Case 'PRIVACY' 'phone absent' ($json -match '9876543210') 'False'
$script:RevealValues = $false   # V2's own masking as used when V2 writes its outputs
Add-Case 'PRIVACY' 'v2 close-button label masked' ((Protect-Text -Text ('Close transaction tab to ' + $secret)) -like '<masked*') 'True'
$script:RevealValues = $true
$e = ''; try { Get-SafeScreenshotPath -Path 'E:\vyaparDOC\screenshots\x.png' | Out-Null } catch { $e = $_.Exception.Message }
Add-Case 'PRIVACY' 'screenshot inside project refused' ($e -like 'PRIVACY*') 'True'
Add-Case 'PRIVACY' 'screenshot in TEMP allowed' ((Get-SafeScreenshotPath -Path (Join-Path $env:TEMP 'x.png')) -like '*x.png') 'True'
$wf = New-Wf -Obs $passSeq; $null = Invoke-SaleDraft -Wf $wf -Customer 'Test Customer' -Item 'Sample Item' -Quantity 2
$full = ConvertTo-MaskedJson -Object ([pscustomobject]@{ Results = $wf.Results; Last = (Get-PersistableObservation $wf.LastObservation) }) -MaskTerms @($wf.MaskTerms) -Depth 9
Add-Case 'PRIVACY full run output' 'customer name absent' ($full -match 'Test Customer') 'False'
Add-Case 'PRIVACY full run output' 'firm name absent' ($full -match 'Test Firm') 'False'

# ---- results ----
$passed = @($cases | Where-Object { $_.passed }).Count; $failed = $cases.Count - $passed
$doc = [pscustomobject]@{ suite = 'VyaparSaleWorkflow offline tests'; run = (Get-Date -Format 'yyyy-MM-dd HH:mm:ss'); total = $cases.Count; passed = $passed; failed = $failed; cases = $cases }
$j = ConvertTo-Json -InputObject $doc -Depth 5
[System.IO.File]::WriteAllText((Join-Path $resDir 'latest.json'), $j, (New-Object System.Text.UTF8Encoding($false)))
[System.IO.File]::WriteAllText((Join-Path $resDir ('results-' + (Get-Date -Format 'yyyyMMdd-HHmmss') + '.json')), $j, (New-Object System.Text.UTF8Encoding($false)))
Write-Host ('TOTAL: ' + $passed + ' passed, ' + $failed + ' failed')
if ($failed -gt 0) { exit 1 } else { exit 0 }
