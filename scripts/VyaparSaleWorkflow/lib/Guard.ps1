# Guard.ps1 - safety checks on observations, emergency stop, privacy helpers. Pure / read-only.

# Emergency stop: Scroll Lock ON (global toggle state, readable without hooks) or a kill file containing STOP.
function Test-KillSwitch {
    param([hashtable]$Wf)
    if ($Wf.Config.UseScrollLock) {
        try { Add-Type -AssemblyName System.Windows.Forms; if ([System.Windows.Forms.Control]::IsKeyLocked([System.Windows.Forms.Keys]::Scroll)) { return 'Scroll Lock is ON (emergency stop key)' } } catch { }
    }
    $f = [string]$Wf.Config.KillFile
    if ($f -and (Test-Path -LiteralPath $f)) { try { if (([System.IO.File]::ReadAllText($f)).Trim() -eq 'STOP') { return ('kill file ' + $f + ' contains STOP') } } catch { } }
    return $null
}

# Returns $null when the observation is safe for the given phase, else @{ Code; Detail }.
#   Phase: 'home' (expect no form), 'form' (Sale active, no overlays), 'selecting' (Sale active, suggestion list allowed)
function Test-ObservationSafe {
    param([hashtable]$Wf, $Obs, [string]$Phase)
    if ($null -eq $Obs) { return @{ Code = 'UIA_TREE_LOST'; Detail = 'no observation' } }
    if ([int]$Obs.Nodes -lt 50 -or @($Obs.Decisions | Where-Object { $_ -like '*not exposed to UI Automation*' }).Count) { return @{ Code = 'UIA_TREE_LOST'; Detail = ('tree nodes=' + $Obs.Nodes) } }
    foreach ($w in @($Obs.Windows)) { if ([string]$w -notlike 'TARGET*') { return @{ Code = 'UNEXPECTED_DIALOG'; Detail = ('unexpected window: ' + $w) } } }
    foreach ($o in @($Obs.Overlays)) {
        $kind = ([string]$o -split ' :: ')[0]
        # Vyapar opens the customer list by itself when the new Sale form focuses the Customer field (seen live).
        # A list attached to the FOCUSED party/item field is part of the form; any other open list is not.
        $listOwnedByFocus = ([string]$Obs.Focus -match '^(salePurchasePartyDropdown|salePurchaseItemDropdown\d+)$')
        if ($kind -like 'Suggestion list*') { if ($Phase -eq 'selecting' -or ($Phase -in @('form', 'transition', 'home') -and $listOwnedByFocus)) { continue } else { return @{ Code = 'UNEXPECTED_DIALOG'; Detail = 'suggestion list open outside a selection step' } } }
        if ($kind -like 'Onboarding*') { continue }
        return @{ Code = 'UNEXPECTED_DIALOG'; Detail = $kind }
    }
    if (@($Obs.Decisions | Where-Object { $_ -like 'STOP: visual*' }).Count) { return @{ Code = 'UNEXPECTED_DIALOG'; Detail = 'visual check: dialog not exposed to UIA' } }
    $mods = @($Obs.Modules)
    if ($mods -contains 'AddParty') { return @{ Code = 'UNEXPECTED_DIALOG'; Detail = 'Add Party dialog opened' } }
    if ($mods -contains 'AddItem') { return @{ Code = 'UNEXPECTED_DIALOG'; Detail = 'Add Item panel opened' } }
    if ($Phase -eq 'home') { if ($Obs.ActiveModule) { return @{ Code = 'PRECONDITION_FAILED'; Detail = ('a form is already open (' + $Obs.ActiveModule + '); close it manually first') } } }
    elseif ($Phase -eq 'transition') { if ($Obs.ActiveModule -and $Obs.ActiveModule -ne 'Sale') { return @{ Code = 'UNEXPECTED_NAVIGATION'; Detail = ('"' + $Obs.ActiveModule + '" opened instead of Sale') } } }
    else { if ($Obs.ActiveModule -ne 'Sale') { return @{ Code = 'UNEXPECTED_NAVIGATION'; Detail = ('active module is "' + $Obs.ActiveModule + '", expected Sale') } } }
    if ($Wf.UsedKeyboard -and -not $Obs.VyaparInFront) { return @{ Code = 'FOREGROUND_CHANGED'; Detail = 'keyboard input was used and Vyapar is no longer the foreground window' } }
    return $null
}

# ---- privacy ----
function Get-SafeScreenshotPath {
    param([string]$Path, [string]$ProjectRoot = 'E:\vyaparDOC')
    $full = [System.IO.Path]::GetFullPath($Path)
    if ($full.StartsWith([System.IO.Path]::GetFullPath($ProjectRoot), [StringComparison]::OrdinalIgnoreCase)) { throw 'PRIVACY: screenshots may not be stored inside the project folder.' }
    return $full
}

function Get-PersistableObservation {
    param($Obs)
    if ($null -eq $Obs) { return $null }
    $fields = @()
    foreach ($f in @($Obs.Fields)) {
        $v = $f.Value
        if ($f.Key -in @('partyPhone')) { if ($v) { $v = '<masked len=' + ([string]$v).Length + '>' } }
        $fields += [pscustomobject]@{ Key = $f.Key; Status = $f.Status; Value = $v; ReadOnly = $f.ReadOnly; Enabled = $f.Enabled; HasFocus = $f.HasFocus }
    }
    return [pscustomobject]@{ Step = $Obs.Step; Time = $Obs.Time; VyaparInFront = $Obs.VyaparInFront; ActiveModule = $Obs.ActiveModule; Modules = $Obs.Modules
        Verdict = $Obs.Verdict; Overlays = @($Obs.Overlays | ForEach-Object { ([string]$_ -split ' :: ')[0] }); Windows = $Obs.Windows; Decisions = $Obs.Decisions
        Focus = $Obs.Focus; Nodes = $Obs.Nodes; TabTitle = $Obs.TabTitle; BalShown = $Obs.BalShown
        Suggestions = @($Obs.Suggestions | ForEach-Object { [pscustomobject]@{ AutomationId = $_.AutomationId; FirstText = $_.FirstText; IsAddRow = $_.IsAddRow } })
        Fields = $fields }
}

# Final masking before anything is written: every mask term (requested customer, firm, ...) is replaced,
# and balances shown next to "BAL:" are dropped by Get-PersistableObservation (no raw header/suggestion texts).
function ConvertTo-MaskedJson {
    param($Object, [string[]]$MaskTerms, [int]$Depth = 8)
    $json = ConvertTo-Json -InputObject $Object -Depth $Depth
    $i = 0
    foreach ($t in @($MaskTerms | Where-Object { $_ -and $_.Trim().Length -ge 2 } | Sort-Object Length -Descending)) {
        $i++
        $json = [regex]::Replace($json, [regex]::Escape($t), ('<masked:term' + $i + ' len=' + $t.Length + '>'), [System.Text.RegularExpressions.RegexOptions]::IgnoreCase)
    }
    return $json
}
