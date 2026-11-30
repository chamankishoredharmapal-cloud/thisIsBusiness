# Workflow.ps1 - VyaparSaleWorkflow operations. Each returns a structured result and moves the state machine.
# No operation can save: there is no code path to any commit control, and the input layer denies them anyway.

function Get-WfObservation { param([hashtable]$Wf, [string]$Step) $o = & $Wf.Adapter.Observe $Wf $Step; $Wf.LastObservation = $o; return $o }

function Wait-WfCondition {
    param([hashtable]$Wf, [scriptblock]$Predicate, [string]$Phase, [string]$Step, [int]$TimeoutSec = 0)
    if ($TimeoutSec -le 0) { $TimeoutSec = $Wf.Config.TimeoutSec }
    $clock = [System.Diagnostics.Stopwatch]::StartNew(); $polls = 0; $obs = $null
    while ($true) {
        $k = Test-KillSwitch -Wf $Wf
        if ($k) { return @{ Ok = $false; Code = 'KILL_SWITCH'; Detail = $k; Obs = $obs } }
        $obs = Get-WfObservation -Wf $Wf -Step $Step
        $bad = Test-ObservationSafe -Wf $Wf -Obs $obs -Phase $Phase
        if ($bad -and $bad.Code -eq 'UIA_TREE_LOST') {
            # Electron re-renders the page when a form opens: a single sparse snapshot is transient (seen live:
            # 31 nodes right after opening Sale, 228 a moment later). Only a tree that STAYS lost stops the run.
            $polls++
            if ($polls -ge $Wf.Config.MaxPolls -or $clock.Elapsed.TotalSeconds -ge $TimeoutSec) { return @{ Ok = $false; Code = $bad.Code; Detail = ($bad.Detail + ' (persisted for ' + $polls + ' observations)'); Obs = $obs } }
            & $Wf.Adapter.Pause $Wf.Config.PollMs
            continue
        }
        if ($bad) { return @{ Ok = $false; Code = $bad.Code; Detail = $bad.Detail; Obs = $obs } }
        if (& $Predicate $obs) { return @{ Ok = $true; Code = 'OK'; Detail = ''; Obs = $obs } }
        $polls++
        if ($polls -ge $Wf.Config.MaxPolls -or $clock.Elapsed.TotalSeconds -ge $TimeoutSec) { return @{ Ok = $false; Code = 'TIMEOUT'; Detail = ('condition not met after ' + $polls + ' observation(s)'); Obs = $obs } }
        & $Wf.Adapter.Pause $Wf.Config.PollMs
    }
}

# Runs one adapter action; converts thrown safety errors into codes.
function Invoke-WfAction {
    param([hashtable]$Wf, [scriptblock]$Action)
    $k = Test-KillSwitch -Wf $Wf
    if ($k) { return @{ Ok = $false; Code = 'KILL_SWITCH'; Detail = $k } }
    try { & $Action; return @{ Ok = $true; Code = 'OK'; Detail = '' } }
    catch {
        $m = [string]$_.Exception.Message
        $code = 'ACTION_FAILED'
        foreach ($c in @('KILL_SWITCH', 'INPUT_DENIED', 'FOREGROUND_CHANGED', 'FOCUS_MISMATCH', 'AMBIGUOUS_MATCH', 'ACTION_FAILED')) { if ($m -like ($c + '*')) { $code = $c; break } }
        return @{ Ok = $false; Code = $code; Detail = $m }
    }
}

function Stop-WfOp { param([hashtable]$Wf, [string]$Op, $Res, [string]$Field = '', [string]$Requested = '') return (Complete-Op -Wf $Wf -Result (New-OpResult -Operation $Op -Success $false -Code $Res.Code -Field $Field -Requested $Requested -Detail $Res.Detail -Data (Get-PersistableObservation $Res.Obs))) }

# ---------------- open_sale ----------------
function Open-SaleForm {
    param([hashtable]$Wf)
    $op = 'open_sale'
    $chk = Test-WfCanRun -Wf $Wf -RequiredStates @('IDLE') -Operation $op; if ($chk) { return (Complete-Op -Wf $Wf -Result $chk) }
    $pre = Wait-WfCondition -Wf $Wf -Predicate { param($o) $true } -Phase 'home' -Step 'open-pre'
    if (-not $pre.Ok) {
        # Adopt an already-open Sale form ONLY if it is completely blank (no input is needed to adopt it).
        $o = $pre.Obs
        $blank = ($pre.Code -eq 'PRECONDITION_FAILED' -and $o.ActiveModule -eq 'Sale' -and -not (Get-ObsValue $o 'partyField') -and -not (Get-ObsValue $o 'row0.item') -and -not (Get-ObsValue $o 'row0.qty') -and -not (Get-ObsValue $o 'total'))
        if (-not $blank) { return (Stop-WfOp $Wf $op $pre) }
        $chkForm = Test-ObservationSafe -Wf $Wf -Obs $o -Phase 'form'
        if ($chkForm) { return (Stop-WfOp $Wf $op @{ Code = $chkForm.Code; Detail = $chkForm.Detail; Obs = $o }) }
        $data = [pscustomobject]@{ invoiceNumber = (Get-ObsValue $o 'invoiceNumber'); invoiceDate = (Get-ObsValue $o 'invoiceDate'); tab = $o.TabTitle }
        return (Complete-Op -Wf $Wf -Result (New-OpResult -Operation $op -Success $true -Code 'OK' -Field 'sale_form' -Verified $true -Method 'adopted an already-open BLANK Sale form (no input)' -Data $data) -SuccessState 'SALE_OPEN')
    }
    $method = 'UIA focus + UIA Invoke on TXN_TYPE_SALE'
    # UIA focus first: brings Vyapar to the foreground (a background Chromium window renders slowly - suspected cause
    # of a 12 s open timeout) and keyboard entry later needs the foreground anyway. Focus is not an action in Vyapar.
    $a = Invoke-WfAction -Wf $Wf -Action { & $Wf.Adapter.FocusEl $Wf 'TXN_TYPE_SALE' }
    if (-not $a.Ok) { return (Stop-WfOp $Wf $op $a) }
    $a = Invoke-WfAction -Wf $Wf -Action { & $Wf.Adapter.InvokeEl $Wf 'TXN_TYPE_SALE' 'Add Sale' }
    if (-not $a.Ok) { return (Stop-WfOp $Wf $op $a) }
    $isOpen = { param($o) $o.ActiveModule -eq 'Sale' -and @($o.Fields | Where-Object { $_.Key -eq 'partyField' -and $_.Status -eq 'FOUND' }).Count -eq 1 }
    # ONE open action only. Evidence 2026-11-25: an ALT+S fallback after a slow Invoke made Vyapar ask
    # "Current changes will be discarded" - repeating an action whose outcome is unknown is a double-action hazard.
    $w = Wait-WfCondition -Wf $Wf -Predicate $isOpen -Phase 'transition' -Step 'open-wait' -TimeoutSec ([math]::Max(20, $Wf.Config.TimeoutSec))
    if (-not $w.Ok) {
        if ($w.Code -eq 'TIMEOUT') { $w.Code = 'SALE_NOT_OPENED'; $w.Detail = ('Sale form not recognised after one open action (modules seen: ' + (@($w.Obs.Modules) -join ',') + '); no second action sent') }
        return (Stop-WfOp $Wf $op $w)
    }
    $chkForm = Test-ObservationSafe -Wf $Wf -Obs $w.Obs -Phase 'form'
    if ($chkForm) { return (Stop-WfOp $Wf $op @{ Code = $chkForm.Code; Detail = $chkForm.Detail; Obs = $w.Obs }) }
    if ((Get-ObsValue $w.Obs 'partyField') -or (Get-ObsValue $w.Obs 'row0.item')) { return (Stop-WfOp $Wf $op @{ Code = 'PRECONDITION_FAILED'; Detail = 'the opened Sale form is not empty'; Obs = $w.Obs }) }
    $data = [pscustomobject]@{ invoiceNumber = (Get-ObsValue $w.Obs 'invoiceNumber'); invoiceDate = (Get-ObsValue $w.Obs 'invoiceDate'); tab = $w.Obs.TabTitle }
    return (Complete-Op -Wf $Wf -Result (New-OpResult -Operation $op -Success $true -Code 'OK' -Field 'sale_form' -Verified $true -Method $method -Data $data) -SuccessState 'SALE_OPEN')
}

# ---------------- select_firm (read + verify; never changes the firm in this version) ----------------
function Select-SaleFirm {
    param([hashtable]$Wf, [string]$Expected = '')
    $op = 'select_firm'
    $chk = Test-WfCanRun -Wf $Wf -RequiredStates @('SALE_OPEN') -Operation $op; if ($chk) { return (Complete-Op -Wf $Wf -Result $chk) }
    $w = Wait-WfCondition -Wf $Wf -Predicate { param($o) $true } -Phase 'form' -Step 'firm'
    if (-not $w.Ok) { return (Stop-WfOp $Wf $op $w -Field 'firm' -Requested $Expected) }
    $fs = Get-ObsField $w.Obs 'firmSelector'
    if (-not $fs -or $fs.Status -ne 'FOUND') {
        if ($Expected) { return (Stop-WfOp $Wf $op @{ Code = 'FIRM_SELECTOR_ABSENT'; Detail = 'expected a firm but no firm selector is shown'; Obs = $w.Obs } -Field 'firm' -Requested $Expected) }
        return (Complete-Op -Wf $Wf -Result (New-OpResult -Operation $op -Success $true -Code 'OK' -Field 'firm' -Verified $false -Detail 'no firm selector shown (single-firm company)'))
    }
    $shown = [string]$fs.Display
    if ($shown) { $Wf.MaskTerms.Add($shown) }
    if ($Expected -and (Get-NormText $shown) -ne (Get-NormText $Expected)) { return (Stop-WfOp $Wf $op @{ Code = 'FIRM_MISMATCH'; Detail = 'selected firm differs from the requested firm; changing firms is not automated'; Obs = $w.Obs } -Field 'firm' -Requested $Expected) }
    $detail = 'firm read from the firm selector'; if (-not $Expected) { $detail += ' (no firm requested: default firm kept)' }
    return (Complete-Op -Wf $Wf -Result (New-OpResult -Operation $op -Success $true -Code 'OK' -Field 'firm' -Requested $Expected -Selected $shown -Verified ([bool]$Expected -or [bool]$shown) -Method 'UIA read' -Detail $detail))
}

# ---------------- select_existing_customer / select_existing_item ----------------
function Select-ExistingEntity {
    param([hashtable]$Wf, [ValidateSet('CUSTOMER', 'ITEM')][string]$Kind, [string]$Name, [int]$Row = 0)
    if ($Kind -eq 'CUSTOMER') { $op = 'select_existing_customer'; $fieldId = 'salePurchasePartyDropdown'; $fieldKey = 'partyField'; $need = @('SALE_OPEN'); $okState = 'CUSTOMER_SELECTED'; $Wf.MaskTerms.Add($Name) }
    else { $op = 'select_existing_item'; $fieldId = 'salePurchaseItemDropdown' + $Row; $fieldKey = 'row' + $Row + '.item'; $need = @('CUSTOMER_SELECTED', 'ITEM_SELECTED', 'LINES_VALIDATED'); $okState = 'ITEM_SELECTED' }
    $field = $Kind.ToLower()
    $chk = Test-WfCanRun -Wf $Wf -RequiredStates $need -Operation $op; if ($chk) { return (Complete-Op -Wf $Wf -Result $chk) }
    $w = Wait-WfCondition -Wf $Wf -Predicate { param($o) $true } -Phase 'form' -Step ($op + '-pre')
    if (-not $w.Ok) { return (Stop-WfOp $Wf $op $w $field $Name) }
    $f = Get-ObsField $w.Obs $fieldKey
    if (-not $f -or $f.Status -ne 'FOUND') { return (Stop-WfOp $Wf $op @{ Code = 'FIELD_NOT_FOUND'; Detail = $fieldKey; Obs = $w.Obs } $field $Name) }
    if ([string]$f.Value) { return (Stop-WfOp $Wf $op @{ Code = 'FIELD_NOT_EMPTY'; Detail = ($fieldKey + ' already has a value'); Obs = $w.Obs } $field $Name) }

    # 1) search text. Evidence (live, 2026-11-25): UIA ValuePattern changes the DOM text WITHOUT the React/autosuggest
    #    input handling - no filtered list appears and the field can be left in a stuck state. Therefore search text is
    #    entered with real keyboard events into the UIA-focused, UIA-verified field (UIA focus also brings Vyapar forward).
    $method = 'UIA focus + keyboard'
    $a = Invoke-WfAction -Wf $Wf -Action { & $Wf.Adapter.TypeText $Wf $fieldId $Name 0 }
    if (-not $a.Ok) { return (Stop-WfOp $Wf $op $a $field $Name) }
    # the list must belong to OUR text (Vyapar shows an unfiltered list before typing), so require the field value too
    $hasList = { param($o) @($o.Suggestions).Count -gt 0 -and (Get-NormText (Get-ObsValue $o $fieldKey)) -eq (Get-NormText $Name) }
    $s = Wait-WfCondition -Wf $Wf -Predicate $hasList -Phase 'selecting' -Step ($op + '-suggest') -TimeoutSec 6
    if (-not $s.Ok) {
        if ($s.Code -eq 'TIMEOUT') {
            $typed = (Get-NormText (Get-ObsValue $Wf.LastObservation $fieldKey)) -eq (Get-NormText $Name)
            if ($typed) { $s.Code = 'NO_SUGGESTIONS'; $s.Detail = 'text is in the field but Vyapar shows no suggestion list (field may be in a stuck state) - not retried' }
            else { $s.Code = 'READBACK_MISMATCH'; $s.Detail = 'typed text did not appear in the field' }
        }
        return (Stop-WfOp $Wf $op $s $field $Name)
    }

    # 1b) the list must be stable: two consecutive observations with the same rows (filtering is asynchronous)
    $sigOf = { param($o) ((@($o.Suggestions) | ForEach-Object { [string]$_.AutomationId + '=' + (Get-NormText $_.FirstText) }) -join '|') }
    $stable = $false; $prev = & $sigOf $s.Obs
    for ($i = 0; $i -lt 6 -and -not $stable; $i++) {
        & $Wf.Adapter.Pause $Wf.Config.PollMs
        $s2 = Wait-WfCondition -Wf $Wf -Predicate $hasList -Phase 'selecting' -Step ($op + '-stable')
        if (-not $s2.Ok) { return (Stop-WfOp $Wf $op $s2 $field $Name) }
        $cur = & $sigOf $s2.Obs
        if ($cur -eq $prev) { $stable = $true; $s = $s2 } else { $prev = $cur; $s = $s2 }
    }
    if (-not $stable) { return (Stop-WfOp $Wf $op @{ Code = 'SUGGESTIONS_UNSTABLE'; Detail = 'suggestion list kept changing'; Obs = $s.Obs } $field $Name) }
    # 2) deterministic choice - never guess
    $choice = Resolve-SuggestionChoice -Suggestions $s.Obs.Suggestions -Requested $Name -Kind $Kind
    if ($choice.Code -ne 'OK') {
        $r = New-OpResult -Operation $op -Success $false -Code $choice.Code -Field $field -Requested $Name -Method $method -Detail $choice.Detail -Data ([pscustomobject]@{ counts = $choice.Info; observation = (Get-PersistableObservation $s.Obs) })
        return (Complete-Op -Wf $Wf -Result $r)
    }
    $pick = $choice.Choice
    # 3) select: move the keyboard highlight onto the chosen row (verified after every key), then a gated Enter.
    #    Evidence 2026-11-25: UIA Invoke on suggestion rows closed the list WITHOUT selecting and left the field stuck,
    #    so Invoke is not used for suggestions.
    $cur = $s.Obs
    $hlOf = { param($o) @(@($o.Suggestions) | Where-Object { $_.Highlighted }) }
    $reached = $false
    for ($i = 0; $i -le (@($cur.Suggestions).Count + 1); $i++) {
        $h = @(& $hlOf $cur)   # @() matters: a single highlighted row would otherwise be unwrapped (PS 5.1)
        if ($h.Count -eq 1 -and $h[0].AutomationId -eq $pick.AutomationId) { $reached = $true; break }
        if ($h.Count -gt 1) { return (Stop-WfOp $Wf $op @{ Code = 'AMBIGUOUS_MATCH'; Detail = 'more than one highlighted suggestion'; Obs = $cur } $field $Name) }
        $a = Invoke-WfAction -Wf $Wf -Action { & $Wf.Adapter.KeyDown $Wf $fieldId }
        if (-not $a.Ok) { return (Stop-WfOp $Wf $op $a $field $Name) }
        $nx = Wait-WfCondition -Wf $Wf -Predicate { param($o) @($o.Suggestions | Where-Object { $_.AutomationId -eq $pick.AutomationId -and (Get-NormText $_.FirstText) -eq (Get-NormText $pick.FirstText) }).Count -eq 1 } -Phase 'selecting' -Step ($op + '-highlight')
        if (-not $nx.Ok) { if ($nx.Code -eq 'TIMEOUT') { $nx.Code = 'SELECTION_NOT_CONFIRMED'; $nx.Detail = 'the chosen row disappeared or changed while moving the highlight' }; return (Stop-WfOp $Wf $op $nx $field $Name) }
        $cur = $nx.Obs
    }
    if (-not $reached) { return (Stop-WfOp $Wf $op @{ Code = 'HIGHLIGHT_NOT_REACHED'; Detail = 'keyboard highlight never reached the chosen row; Enter NOT sent'; Obs = $cur } $field $Name) }
    $a = Invoke-WfAction -Wf $Wf -Action { & $Wf.Adapter.EnterOn $Wf $fieldId $pick.AutomationId $pick.FirstText }
    if (-not $a.Ok) { return (Stop-WfOp $Wf $op $a $field $Name) }
    # 4) verify the entity is really selected (not just typed)
    if ($Kind -eq 'CUSTOMER') { $isSel = { param($o) (Test-CustomerSelected -Obs $o -Requested $Name).Verified } } else { $isSel = { param($o) (Test-ItemSelected -Obs $o -Row $Row -Requested $Name).Verified } }
    $v = Wait-WfCondition -Wf $Wf -Predicate $isSel -Phase 'selecting' -Step ($op + '-verify')
    if (-not $v.Ok) {
        if ($v.Code -eq 'TIMEOUT') { $v.Code = 'SELECTION_NOT_CONFIRMED'; $v.Detail = 'Enter on the verified highlighted row did not produce the selection signals; coordinate fallback is NOT automated (operator only)' }
        return (Stop-WfOp $Wf $op $v $field $Name)
    }
    $post = Test-ObservationSafe -Wf $Wf -Obs $v.Obs -Phase 'form'
    if ($post) { return (Stop-WfOp $Wf $op @{ Code = $post.Code; Detail = $post.Detail; Obs = $v.Obs } $field $Name) }
    if ($Kind -eq 'CUSTOMER') { $sig = Test-CustomerSelected -Obs $v.Obs -Requested $Name; $sel = Get-ObsValue $v.Obs 'partyField' }
    else { $sig = Test-ItemSelected -Obs $v.Obs -Row $Row -Requested $Name; $sel = $sig.CanonicalName }
    $r = New-OpResult -Operation $op -Success $true -Code 'OK' -Field $field -Requested $Name -Selected $sel -Verified $true -Method ($method + '; keyboard highlight + verified Enter on ' + $pick.AutomationId) -Detail $choice.Detail -Data ([pscustomobject]@{ signals = $sig; counts = $choice.Info })
    return (Complete-Op -Wf $Wf -Result $r -SuccessState $okState)
}

function Select-ExistingCustomer { param([hashtable]$Wf, [string]$Name) return (Select-ExistingEntity -Wf $Wf -Kind 'CUSTOMER' -Name $Name) }
function Select-ExistingItem { param([hashtable]$Wf, [string]$Name, [int]$Row = 0) return (Select-ExistingEntity -Wf $Wf -Kind 'ITEM' -Name $Name -Row $Row) }

# ---------------- set_quantity ----------------
function Set-LineQuantity {
    param([hashtable]$Wf, [int]$Row, [double]$Quantity)
    $op = 'set_quantity'; $id = 'qty' + $Row; $key = 'row' + $Row + '.qty'
    $chk = Test-WfCanRun -Wf $Wf -RequiredStates @('ITEM_SELECTED') -Operation $op; if ($chk) { return (Complete-Op -Wf $Wf -Result $chk) }
    $w = Wait-WfCondition -Wf $Wf -Predicate { param($o) $true } -Phase 'form' -Step 'qty-pre'
    if (-not $w.Ok) { return (Stop-WfOp $Wf $op $w 'quantity' ([string]$Quantity)) }
    $txt = ([string]$Quantity)
    $prevQty = ConvertTo-Num (Get-ObsValue $w.Obs $key)
    $prevAmt = Get-ObsValue $w.Obs ('row' + $Row + '.amount')
    $done = { param($o) $q = ConvertTo-Num (Get-ObsValue $o $key); (Test-AmountEqual $q $Quantity) -and (($prevQty -ne $null -and (Test-AmountEqual $prevQty $Quantity)) -or (Get-ObsValue $o ('row' + $Row + '.amount')) -ne $prevAmt) }
    # same evidence as for search text: real keyboard events into the UIA-focused qty field; the existing value
    # (Vyapar defaults it to 1 after item selection) is removed with End + Backspace x its length.
    $method = 'UIA focus + keyboard'
    $cur = [string](Get-ObsValue $w.Obs $key)
    $a = Invoke-WfAction -Wf $Wf -Action { & $Wf.Adapter.TypeText $Wf $id $txt $cur.Length }
    if (-not $a.Ok) { return (Stop-WfOp $Wf $op $a 'quantity' $txt) }
    $r = Wait-WfCondition -Wf $Wf -Predicate $done -Phase 'form' -Step 'qty-verify' -TimeoutSec 6
    if (-not $r.Ok) { if ($r.Code -eq 'TIMEOUT') { $r.Code = 'READBACK_MISMATCH'; $r.Detail = 'quantity read-back differs from the requested value' }; return (Stop-WfOp $Wf $op $r 'quantity' $txt) }
    $rb = Get-ObsValue $r.Obs $key
    return (Complete-Op -Wf $Wf -Result (New-OpResult -Operation $op -Success $true -Code 'OK' -Field ('quantity row ' + $Row) -Requested $txt -Selected $rb -Verified $true -Method $method))
}

# ---------------- read_line ----------------
function Read-SaleLine {
    param([hashtable]$Wf, [int]$Row)
    $op = 'read_line'
    $chk = Test-WfCanRun -Wf $Wf -RequiredStates @('ITEM_SELECTED', 'LINES_VALIDATED', 'TOTAL_VERIFIED') -Operation $op; if ($chk) { return (Complete-Op -Wf $Wf -Result $chk) }
    $w = Wait-WfCondition -Wf $Wf -Predicate { param($o) $true } -Phase 'form' -Step ('read-line-' + $Row)
    if (-not $w.Ok) { return (Stop-WfOp $Wf $op $w ('line ' + $Row)) }
    $o = $w.Obs; $p = 'row' + $Row + '.'
    $line = [pscustomobject]@{ Row = $Row; Item = (Get-ObsValue $o ($p + 'item')); QtyText = (Get-ObsValue $o ($p + 'qty')); RateText = (Get-ObsValue $o ($p + 'rate'))
        DiscountPctText = (Get-ObsValue $o ($p + 'discountPercent')); DiscountAmtText = (Get-ObsValue $o ($p + 'discountAmount')); TaxText = (Get-ObsValue $o ($p + 'taxPercent'))
        TaxAmountText = (Get-ObsValue $o ($p + 'taxAmount')); AmountText = (Get-ObsValue $o ($p + 'amount')); Unit = (Get-ObsValue $o ($p + 'unit'))
        Qty = $null; Rate = $null; DiscountPct = $null; DiscountAmt = $null; TaxPct = $null; TaxAmount = $null; Amount = $null }
    $line.Qty = ConvertTo-Num $line.QtyText; $line.Rate = ConvertTo-Num $line.RateText; $line.DiscountPct = ConvertTo-Num $line.DiscountPctText
    $line.DiscountAmt = ConvertTo-Num $line.DiscountAmtText; $line.TaxPct = Get-TaxPercent $line.TaxText; $line.TaxAmount = ConvertTo-Num $line.TaxAmountText; $line.Amount = ConvertTo-Num $line.AmountText
    if ($null -eq $line.Qty -or $null -eq $line.Rate -or $null -eq $line.Amount) { return (Stop-WfOp $Wf $op @{ Code = 'READBACK_MISMATCH'; Detail = 'quantity, rate or amount could not be read as numbers'; Obs = $o } ('line ' + $Row)) }
    $Wf.Lines[$Row] = $line
    return (Complete-Op -Wf $Wf -Result (New-OpResult -Operation $op -Success $true -Code 'OK' -Field ('line ' + $Row) -Verified $true -Method 'UIA read' -Data $line))
}

# ---------------- calculate_expected_total / verify ----------------
function Test-SaleLines {
    param([hashtable]$Wf, $ExpectedRate = $null)
    $op = 'validate_lines'
    $chk = Test-WfCanRun -Wf $Wf -RequiredStates @('ITEM_SELECTED') -Operation $op; if ($chk) { return (Complete-Op -Wf $Wf -Result $chk) }
    if ($Wf.Lines.Count -eq 0) { return (Complete-Op -Wf $Wf -Result (New-OpResult -Operation $op -Success $false -Code 'PRECONDITION_FAILED' -Detail 'no line has been read')) }
    $checks = @()
    foreach ($row in ($Wf.Lines.Keys | Sort-Object)) {
        $l = $Wf.Lines[$row]
        if ($null -ne $ExpectedRate -and -not (Test-AmountEqual $l.Rate $ExpectedRate)) { return (Complete-Op -Wf $Wf -Result (New-OpResult -Operation $op -Success $false -Code 'RATE_MISMATCH' -Field ('line ' + $row) -Requested ([string]$ExpectedRate) -Selected ([string]$l.Rate) -Detail 'rate read from Vyapar differs from the expected rate')) }
        if ($null -eq $l.TaxPct) { return (Complete-Op -Wf $Wf -Result (New-OpResult -Operation $op -Success $false -Code 'CALCULATION_MISMATCH' -Field ('line ' + $row) -Detail ('tax rate text not understood: ' + $l.TaxText))) }
        $e = Get-ExpectedLine -Qty $l.Qty -Rate $l.Rate -DiscountPercent $l.DiscountPct -DiscountAmount $l.DiscountAmt -TaxPercent $l.TaxPct
        $ok = Test-AmountEqual $e.Amount $l.Amount
        $taxOk = ($l.TaxPct -eq 0 -and ($null -eq $l.TaxAmount -or (Test-AmountEqual $l.TaxAmount 0))) -or (Test-AmountEqual $e.Tax $l.TaxAmount)
        $checks += [pscustomobject]@{ Row = $row; Qty = $l.Qty; Rate = $l.Rate; ExpectedBase = $e.Base; ExpectedDiscount = $e.Discount; ExpectedTax = $e.Tax; ExpectedAmount = $e.Amount; VyaparAmount = $l.Amount; VyaparTax = $l.TaxAmount; AmountMatch = $ok; TaxMatch = $taxOk }
        if (-not ($ok -and $taxOk)) { return (Complete-Op -Wf $Wf -Result (New-OpResult -Operation $op -Success $false -Code 'CALCULATION_MISMATCH' -Field ('line ' + $row) -Requested ([string]$e.Amount) -Selected ([string]$l.Amount) -Detail 'independent line calculation differs from Vyapar' -Data $checks)) }
    }
    $Wf.LineChecks = $checks
    return (Complete-Op -Wf $Wf -Result (New-OpResult -Operation $op -Success $true -Code 'OK' -Field 'lines' -Verified $true -Method 'independent calculation' -Data $checks) -SuccessState 'LINES_VALIDATED')
}

function Test-SaleTotal {
    param([hashtable]$Wf)
    $op = 'verify_total'
    $chk = Test-WfCanRun -Wf $Wf -RequiredStates @('LINES_VALIDATED') -Operation $op; if ($chk) { return (Complete-Op -Wf $Wf -Result $chk) }
    $w = Wait-WfCondition -Wf $Wf -Predicate { param($o) $true } -Phase 'form' -Step 'total'
    if (-not $w.Ok) { return (Stop-WfOp $Wf $op $w 'total') }
    $ro = Get-ObsField $w.Obs 'roundOffToggle'
    $roundOn = ($ro -and [string]$ro.Toggle -eq 'On')
    $exp = Get-ExpectedTotal -LineAmounts @($Wf.LineChecks | ForEach-Object { [double]$_.ExpectedAmount }) -RoundOffEnabled $roundOn
    $vy = ConvertTo-Num (Get-ObsValue $w.Obs 'total')
    $data = [pscustomobject]@{ ExpectedSum = $exp.Sum; ExpectedRoundOff = $exp.RoundOff; ExpectedTotal = $exp.Total; VyaparTotal = $vy; RoundOffEnabled = $roundOn; VyaparRoundOff = (Get-ObsValue $w.Obs 'roundOffAmount') }
    if (-not (Test-AmountEqual $exp.Total $vy)) { return (Complete-Op -Wf $Wf -Result (New-OpResult -Operation $op -Success $false -Code 'CALCULATION_MISMATCH' -Field 'total' -Requested ([string]$exp.Total) -Selected ([string]$vy) -Detail 'expected total differs from Vyapar total' -Data $data)) }
    return (Complete-Op -Wf $Wf -Result (New-OpResult -Operation $op -Success $true -Code 'OK' -Field 'total' -Requested ([string]$exp.Total) -Selected ([string]$vy) -Verified $true -Method 'independent calculation' -Data $data) -SuccessState 'TOTAL_VERIFIED')
}

function Complete-ForApproval {
    param([hashtable]$Wf)
    $op = 'ready_for_approval'
    $chk = Test-WfCanRun -Wf $Wf -RequiredStates @('TOTAL_VERIFIED') -Operation $op; if ($chk) { return (Complete-Op -Wf $Wf -Result $chk) }
    $w = Wait-WfCondition -Wf $Wf -Predicate { param($o) $true } -Phase 'form' -Step 'final'
    if (-not $w.Ok) { return (Stop-WfOp $Wf $op $w) }
    $data = [pscustomobject]@{ note = 'Stopped before Save. A human must review and decide.'; saveControlPresent = (@($w.Obs.Fields | Where-Object { $_.Key -eq 'save' -and $_.Status -eq 'FOUND' }).Count -eq 1); observation = (Get-PersistableObservation $w.Obs) }
    return (Complete-Op -Wf $Wf -Result (New-OpResult -Operation $op -Success $true -Code 'OK' -Verified $true -Data $data) -SuccessState 'READY_FOR_APPROVAL')
}

# Whole draft in one call (stops at the first failure).
function Invoke-SaleDraft {
    param([hashtable]$Wf, [string]$Customer, [string]$Item, [double]$Quantity, $ExpectedRate = $null, [string]$ExpectedFirm = '')
    $steps = @(
        { Open-SaleForm -Wf $Wf },
        { Select-SaleFirm -Wf $Wf -Expected $ExpectedFirm },
        { Select-ExistingCustomer -Wf $Wf -Name $Customer },
        { Select-ExistingItem -Wf $Wf -Name $Item -Row 0 },
        { Set-LineQuantity -Wf $Wf -Row 0 -Quantity $Quantity },
        { Read-SaleLine -Wf $Wf -Row 0 },
        { Test-SaleLines -Wf $Wf -ExpectedRate $ExpectedRate },
        { Test-SaleTotal -Wf $Wf },
        { Complete-ForApproval -Wf $Wf }
    )
    foreach ($s in $steps) { $r = & $s; if (-not $r.success) { break } }
    return $Wf.State
}
