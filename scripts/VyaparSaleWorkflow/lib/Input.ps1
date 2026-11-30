# Input.ps1 - THE ONLY FILE ALLOWED TO SEND INPUT TO VYAPAR (enforced by safety\Test-WorkflowSafety.ps1).
# Order of preference: UIA (focus / value / Invoke on the verified element) -> keyboard (only into the verified,
# focused element of the verified Vyapar process). No mouse, no coordinates, no native input APIs.
# Every primitive: 1) emergency stop  2) deny-list  3) allow-list  4) re-reads the live element before acting.

function Get-InputPolicy {
    return @{
        DenyIds   = @('submit', 'submitSend', 'submitPrint', 'submitNew', 'generateEinvoice', 'generateEWB', 'settingIcon', 'settingBtn', 'settingsTab',
                      'close', 'formCloseIcon', 'closeAdjustmentDialog', 'delete', 'cancelInvoice', 'closeFinancialYear', 'upload-bill-cta',
                      'saveBtn', 'saveAndNewBtn', 'saveItemBtn', 'saveAndNewItemFormBtn', 'firstPartyAddBtn', 'firstProductAddBtn', 'TallyExport', 'exportItems')
        DenyName  = '(?i)\b(save|print|share|e-?invoice|e-?way|delete|cancel|close|settings?|import|export|backup|restore|add party|add item|send|whatsapp)\b'
        AllowId   = '^(salePurchasePartyDropdown|salePurchaseItemDropdown\d+|qty\d+|priceUnit\d+|TXN_TYPE_SALE|react-autowhatever-\d+-section-\d+-item-\d+)$'
        # {ENTER} is deliberately NOT here: it can only be sent by Select-WfHighlightedSuggestion after its re-checks.
        AllowKeys = '^(\{END\}|\{HOME\}|\{BACKSPACE( \d{1,3})?\}|\{DOWN\}|%s)$'
    }
}

function Assert-InputAllowed {
    param([hashtable]$Wf, [string]$AutomationId, [string]$Name, [string]$Purpose)
    $k = Test-KillSwitch -Wf $Wf
    if ($k) { throw ('KILL_SWITCH: ' + $k) }
    $p = Get-InputPolicy
    if ($p.DenyIds -contains $AutomationId) { throw ('INPUT_DENIED: AutomationId "' + $AutomationId + '" is on the deny-list (' + $Purpose + ')') }
    # TXN_TYPE_SALE ("Add Sale from top navigation") is the one allowed "Add" control; everything else is checked by name.
    if ($AutomationId -ne 'TXN_TYPE_SALE' -and [string]$Name -match $p.DenyName) { throw ('INPUT_DENIED: control name matches the deny pattern (' + $Purpose + ')') }
    if ($AutomationId -match '^react-autowhatever-' -and [string]$Name -match '^\s*\+?\s*Add\b') { throw ('INPUT_DENIED: "Add ..." suggestion row (' + $Purpose + ')') }
    if ($AutomationId -ne '' -and $AutomationId -notmatch $p.AllowId) { throw ('INPUT_DENIED: AutomationId "' + $AutomationId + '" is not on the allow-list (' + $Purpose + ')') }
    return $true
}

function Find-WfElement {
    param([hashtable]$Ctx, [string]$AutomationId)
    if (-not $Ctx.Window) { throw 'ACTION_FAILED: no target window' }
    $cond = New-Object System.Windows.Automation.PropertyCondition([System.Windows.Automation.AutomationElement]::AutomationIdProperty, $AutomationId)
    $els = $Ctx.Window.FindAll([System.Windows.Automation.TreeScope]::Descendants, $cond)
    if ($els.Count -eq 0) { throw ('ACTION_FAILED: element "' + $AutomationId + '" not found') }
    if ($els.Count -gt 1) { throw ('AMBIGUOUS_MATCH: ' + $els.Count + ' live elements have AutomationId "' + $AutomationId + '"') }
    return $els[0]
}

function Add-InputLog { param([hashtable]$Wf, [string]$Method, [string]$Target, [string]$Detail) $Wf.InputLog.Add([pscustomobject]@{ Time = (Get-Date -Format 'HH:mm:ss.fff'); Method = $Method; Target = $Target; Detail = $Detail }) }

# UIA Invoke (suggestion rows, the top-bar Add Sale button). The element's text is re-checked first.
function Invoke-WfElement {
    param([hashtable]$Wf, [hashtable]$Ctx, [string]$AutomationId, [string]$ExpectedText)
    $el = Find-WfElement -Ctx $Ctx -AutomationId $AutomationId
    $name = [string]$el.Current.Name
    Assert-InputAllowed -Wf $Wf -AutomationId $AutomationId -Name $name -Purpose 'invoke'
    if ($ExpectedText) {
        # Item rows expose column labels as their Name ("Item name 100 0 Stock quantity"); the entry itself is the
        # first non-empty Text child. Re-read it right before acting and require an exact (normalised) match.
        $first = ''
        $texts = $el.FindAll([System.Windows.Automation.TreeScope]::Descendants, (New-Object System.Windows.Automation.PropertyCondition([System.Windows.Automation.AutomationElement]::ControlTypeProperty, [System.Windows.Automation.ControlType]::Text)))
        foreach ($t in $texts) { $tn = [string]$t.Current.Name; if ($tn.Trim()) { $first = $tn; break } }
        if (-not (Test-RowTextMatches -Name $name -FirstText $first -Expected $ExpectedText)) { throw 'ACTION_FAILED: element text changed before invoke (re-read text does not equal the selected entry)' }
        Assert-InputAllowed -Wf $Wf -AutomationId $AutomationId -Name $first -Purpose 'invoke (row text)' | Out-Null
    }
    $ip = $el.GetCurrentPattern([System.Windows.Automation.InvokePattern]::Pattern)
    $ip.Invoke()
    Add-InputLog -Wf $Wf -Method 'UIA Invoke' -Target $AutomationId -Detail ('text len=' + $name.Length)
}

# UIA value set on an allow-listed Edit (search text, quantity).
function Set-WfValue {
    param([hashtable]$Wf, [hashtable]$Ctx, [string]$AutomationId, [string]$Text)
    # Evidence 2026-11-25: on autosuggest fields a UIA value set bypasses React and leaves the field stuck. Refused.
    if ($AutomationId -match '^(salePurchasePartyDropdown|salePurchaseItemDropdown\d+)$') { throw 'INPUT_DENIED: UIA value set is not allowed on autosuggest fields (use focus + keyboard)' }
    $el = Find-WfElement -Ctx $Ctx -AutomationId $AutomationId
    Assert-InputAllowed -Wf $Wf -AutomationId $AutomationId -Name ([string]$el.Current.Name) -Purpose 'set value'
    if ($el.Current.ControlType -ne [System.Windows.Automation.ControlType]::Edit) { throw 'INPUT_DENIED: value can only be set on Edit controls' }
    $vp = $el.GetCurrentPattern([System.Windows.Automation.ValuePattern]::Pattern)
    if ($vp.Current.IsReadOnly) { throw 'INPUT_DENIED: field is read-only' }
    $vp.SetValue($Text)
    Add-InputLog -Wf $Wf -Method 'UIA ValuePattern' -Target $AutomationId -Detail ('len=' + $Text.Length)
}

function Set-WfFocus {
    param([hashtable]$Wf, [hashtable]$Ctx, [string]$AutomationId)
    $el = Find-WfElement -Ctx $Ctx -AutomationId $AutomationId
    Assert-InputAllowed -Wf $Wf -AutomationId $AutomationId -Name ([string]$el.Current.Name) -Purpose 'focus'
    $el.SetFocus()
    Add-InputLog -Wf $Wf -Method 'UIA focus' -Target $AutomationId -Detail ''
}

function ConvertTo-KeyLiteral { param([string]$Text) return ([regex]::Replace($Text, '[\+\^%~\(\)\{\}\[\]]', { param($m) '{' + $m.Value + '}' })) }

# Keyboard: only into the element that UIA reports as focused, owned by a Vyapar process.
#   -Literal text is escaped; otherwise only allow-listed key tokens ({END}, {BACKSPACE n}, %s).
function Send-WfKeys {
    param([hashtable]$Wf, [hashtable]$Ctx, [string]$AutomationId, [string]$Keys, [switch]$Literal)
    Add-Type -AssemblyName System.Windows.Forms
    $f = [System.Windows.Automation.AutomationElement]::FocusedElement
    if ($null -eq $f) { throw 'FOREGROUND_CHANGED: no focused element' }
    $fpid = [int]$f.Current.ProcessId
    if (-not (@($Ctx.ProcInfo.VyaparPids) -contains $fpid)) { throw 'FOREGROUND_CHANGED: keyboard focus is not in Vyapar' }
    $fid = [string]$f.Current.AutomationId
    if ($AutomationId -ne '') {
        if ($fid -ne $AutomationId) { throw ('FOCUS_MISMATCH: focused "' + $fid + '" but target is "' + $AutomationId + '"') }
        Assert-InputAllowed -Wf $Wf -AutomationId $AutomationId -Name ([string]$f.Current.Name) -Purpose 'keyboard'
    } else {
        # page-level key (only ALT+S = open Sale), never while a text field has focus
        Assert-InputAllowed -Wf $Wf -AutomationId '' -Name '' -Purpose 'keyboard page'
        if ($f.Current.ControlType -eq [System.Windows.Automation.ControlType]::Edit) { throw 'FOCUS_MISMATCH: a text field has focus; page shortcut refused' }
        if ($Keys -ne '%s') { throw 'INPUT_DENIED: only ALT+S is allowed as a page-level key' }
    }
    if ($Literal) { $send = ConvertTo-KeyLiteral -Text $Keys }
    else { if ($Keys -notmatch (Get-InputPolicy).AllowKeys) { throw ('INPUT_DENIED: key token not allowed: ' + $Keys) }; $send = $Keys }
    [System.Windows.Forms.SendKeys]::SendWait($send)
    $Wf.UsedKeyboard = $true
    Add-InputLog -Wf $Wf -Method 'keyboard' -Target $(if ($AutomationId) { $AutomationId } else { 'page' }) -Detail $(if ($Literal) { 'text len=' + $Keys.Length } else { $Keys })
}

# Gated Enter: selects the HIGHLIGHTED autosuggest row. Sent only if, re-read live right before the key:
#   focus is in the verified autosuggest input of a Vyapar process; exactly ONE row is highlighted; that row is the
#   chosen row (AutomationId) and its first text equals the chosen entry exactly; it is not an "Add ..." row.
# Evidence 2026-11-25: UIA Invoke on these rows closed the list WITHOUT selecting (Chromium synthetic click races blur).
function Select-WfHighlightedSuggestion {
    param([hashtable]$Wf, [hashtable]$Ctx, [string]$InputId, [string]$RowId, [string]$ExpectedText)
    Add-Type -AssemblyName System.Windows.Forms
    if ($InputId -notmatch '^(salePurchasePartyDropdown|salePurchaseItemDropdown\d+)$') { throw 'INPUT_DENIED: Enter is only allowed in an autosuggest field' }
    $f = [System.Windows.Automation.AutomationElement]::FocusedElement
    if ($null -eq $f -or -not (@($Ctx.ProcInfo.VyaparPids) -contains [int]$f.Current.ProcessId)) { throw 'FOREGROUND_CHANGED: keyboard focus is not in Vyapar' }
    if ([string]$f.Current.AutomationId -ne $InputId) { throw ('FOCUS_MISMATCH: focused "' + $f.Current.AutomationId + '" but target input is "' + $InputId + '"') }
    $row = Find-WfElement -Ctx $Ctx -AutomationId $RowId
    $first = ''
    $texts = $row.FindAll([System.Windows.Automation.TreeScope]::Descendants, (New-Object System.Windows.Automation.PropertyCondition([System.Windows.Automation.AutomationElement]::ControlTypeProperty, [System.Windows.Automation.ControlType]::Text)))
    foreach ($t in $texts) { $tn = [string]$t.Current.Name; if ($tn.Trim()) { $first = $tn; break } }
    Assert-InputAllowed -Wf $Wf -AutomationId $RowId -Name ([string]$row.Current.Name) -Purpose 'enter on suggestion' | Out-Null
    Assert-InputAllowed -Wf $Wf -AutomationId $RowId -Name $first -Purpose 'enter on suggestion (row text)' | Out-Null
    if (-not (Test-RowTextMatches -Name ([string]$row.Current.Name) -FirstText $first -Expected $ExpectedText)) { throw 'ACTION_FAILED: highlighted-row text does not equal the chosen entry' }
    $cond = New-Object System.Windows.Automation.PropertyCondition([System.Windows.Automation.AutomationElement]::ControlTypeProperty, [System.Windows.Automation.ControlType]::ListItem)
    $hl = @(); foreach ($li in $Ctx.Window.FindAll([System.Windows.Automation.TreeScope]::Descendants, $cond)) { if ([string]$li.Current.AutomationId -like 'react-autowhatever-*-item-*' -and [string]$li.Current.ClassName -match 'suggestion--highlighted') { $hl += [string]$li.Current.AutomationId } }
    if ($hl.Count -ne 1 -or $hl[0] -ne $RowId) { throw ('ACTION_FAILED: highlighted rows = [' + ($hl -join ',') + '], expected exactly ' + $RowId) }
    [System.Windows.Forms.SendKeys]::SendWait('{ENTER}')
    $Wf.UsedKeyboard = $true
    Add-InputLog -Wf $Wf -Method 'keyboard Enter (verified highlighted suggestion)' -Target $RowId -Detail ('text len=' + $first.Length)
}
