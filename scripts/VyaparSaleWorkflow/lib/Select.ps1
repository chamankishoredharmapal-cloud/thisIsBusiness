# Select.ps1 - deterministic suggestion choice and selection verification. Pure functions.

# Pre-invoke re-check: the row's first Text must equal the chosen entry; for rows without Text children the
# accessible Name must start with it. (Customer rows: Name "Party 1000", Text "Party"; item rows: Name is labels.)
function Test-RowTextMatches {
    param([string]$Name, [string]$FirstText, [string]$Expected)
    $e = Get-NormText $Expected
    if ($e -eq '') { return $false }
    if ((Get-NormText $FirstText) -ne '') { return ((Get-NormText $FirstText) -eq $e) }
    $n = Get-NormText $Name
    return ($n -eq $e -or $n.StartsWith($e + ' '))
}

function Get-NormText { param([string]$T) if ($null -eq $T) { return '' } return (($T -replace '\s+', ' ').Trim().ToLowerInvariant()) }

function Test-IsAddRow {
    param($Suggestion)
    $first = [string]$Suggestion.FirstText; $texts = [string]$Suggestion.Texts; $name = [string]$Suggestion.Name
    return ($first -match '^\s*\+?\s*Add (Party|Item)\s*$' -or $texts -match '^\s*\+?\s*Add (Party|Item)\b' -or $name -match '^\s*\+?\s*Add (Party|Item)\b')
}

# Rules (never guess):
#   no valid (non "Add ...") suggestion             -> NO_VALID_<KIND>
#   no suggestion whose name equals the request     -> NO_VALID_<KIND>  (detail: no exact match)
#   more than one exact match                       -> AMBIGUOUS_MATCH
#   one exact match but other names CONTAIN request -> AMBIGUOUS_MATCH (e.g. "DOD" vs "DOD sarees")
#   exactly one exact match and nothing similar     -> OK
function Resolve-SuggestionChoice {
    param($Suggestions, [string]$Requested, [ValidateSet('CUSTOMER', 'ITEM')][string]$Kind)
    $req = Get-NormText $Requested
    $all = @($Suggestions)
    $valid = @($all | Where-Object { -not (Test-IsAddRow $_) })
    $info = [ordered]@{ total = $all.Count; addRows = ($all.Count - $valid.Count); valid = $valid.Count; exact = 0; similar = 0 }
    if ($req -eq '') { return @{ Code = 'INVALID_REQUEST'; Choice = $null; Info = $info; Detail = 'empty name' } }
    if ($valid.Count -eq 0) { return @{ Code = ('NO_VALID_' + $Kind); Choice = $null; Info = $info; Detail = 'only "Add ..." rows or no suggestions' } }
    $exact = @($valid | Where-Object { (Get-NormText $_.FirstText) -eq $req })
    $similar = @($valid | Where-Object { (Get-NormText $_.FirstText).Contains($req) })
    $info.exact = $exact.Count; $info.similar = $similar.Count
    if ($exact.Count -gt 1) { return @{ Code = 'AMBIGUOUS_MATCH'; Choice = $null; Info = $info; Detail = ($exact.Count.ToString() + ' suggestions have exactly this name') } }
    if ($exact.Count -eq 1 -and $similar.Count -gt 1) { return @{ Code = 'AMBIGUOUS_MATCH'; Choice = $null; Info = $info; Detail = ($similar.Count.ToString() + ' suggestions contain the requested name') } }
    if ($exact.Count -eq 0) { return @{ Code = ('NO_VALID_' + $Kind); Choice = $null; Info = $info; Detail = ('no exact match among ' + $valid.Count + ' valid suggestion(s)') } }
    return @{ Code = 'OK'; Choice = $exact[0]; Info = $info; Detail = 'exactly one exact match' }
}

function Get-ObsField { param($Obs, [string]$Key) $f = @($Obs.Fields | Where-Object { $_.Key -eq $Key }); if ($f.Count) { return $f[0] } return $null }
function Get-ObsValue { param($Obs, [string]$Key) $f = Get-ObsField $Obs $Key; if ($f) { return [string]$f.Value } return $null }

# Customer selection evidence (observed live, exp2): suggestion list closes, field holds the name,
# the transaction tab is renamed to the party and/or a "BAL:" line appears under the field.
function Test-CustomerSelected {
    param($Obs, [string]$Requested)
    $req = Get-NormText $Requested
    $closed = (@($Obs.Suggestions).Count -eq 0)
    $value = (Get-NormText (Get-ObsValue $Obs 'partyField')) -eq $req
    $tab = (Get-NormText $Obs.TabTitle) -eq $req
    $bal = [bool]$Obs.BalShown
    return [pscustomobject]@{ Verified = ($closed -and $value -and ($tab -or $bal)); SuggestionsClosed = $closed; ValueMatches = $value; TabRenamed = $tab; BalanceShown = $bal }
}

# Item selection evidence (observed live, exp2): list closes, field holds the canonical item name, rate is auto-filled.
function Test-ItemSelected {
    param($Obs, [int]$Row, [string]$Requested)
    $req = Get-NormText $Requested
    $closed = (@($Obs.Suggestions).Count -eq 0)
    $raw = Get-ObsValue $Obs ('row' + $Row + '.item')
    $value = (Get-NormText $raw) -eq $req
    $rate = -not [string]::IsNullOrWhiteSpace((Get-ObsValue $Obs ('row' + $Row + '.rate')))
    return [pscustomobject]@{ Verified = ($closed -and $value -and $rate); SuggestionsClosed = $closed; ValueMatches = $value; RateAutoFilled = $rate; CanonicalName = $raw }
}
