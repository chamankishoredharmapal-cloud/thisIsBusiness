# Engine.ps1 - pure analysis of node records (no UI Automation calls). Works on live and saved trees.

function New-NodeIndex {
    param($Nodes)
    $byId = @{}; $kids = @{}
    foreach ($n in $Nodes) {
        $byId[[int]$n.Id] = $n
        $p = [int]$n.ParentId
        if (-not $kids.ContainsKey($p)) { $kids[$p] = New-Object System.Collections.Generic.List[object] }
        $kids[$p].Add($n)
    }
    return @{ ById = $byId; Kids = $kids; All = @($Nodes) }
}

function Get-DescendantNodes {
    param($Index, [int]$Id)
    $out = New-Object System.Collections.Generic.List[object]
    $stack = New-Object System.Collections.Generic.Stack[int]
    $stack.Push($Id)
    while ($stack.Count -gt 0) {
        $cur = $stack.Pop()
        if ($Index.Kids.ContainsKey($cur)) { foreach ($c in $Index.Kids[$cur]) { $out.Add($c); $stack.Push([int]$c.Id) } }
    }
    return @($out.ToArray() | Sort-Object Id)
}

function Get-AncestorNodes {
    param($Index, $Node, [int]$Max = 90)
    $out = @(); $p = [int]$Node.ParentId; $i = 0
    while ($p -ge 0 -and $Index.ById.ContainsKey($p) -and $i -lt $Max) { $a = $Index.ById[$p]; $out += $a; $p = [int]$a.ParentId; $i++ }
    return $out
}

function Test-HasPattern { param($Node, [string]$Name) return ([string]$Node.Patterns -match ('(^|;)' + [regex]::Escape($Name) + '(;|$)')) }
function Get-DetailValue {
    param($Node, [string]$Key)
    foreach ($part in ([string]$Node.PatternDetail -split ';')) { if ($part -like ($Key + '=*')) { return $part.Substring($Key.Length + 1) } }
    return $null
}
function Test-HasRect { param($Node) return ($null -ne $Node.W -and $null -ne $Node.H -and [double]$Node.W -gt 0 -and [double]$Node.H -gt 0) }
function Get-CenterX { param($Node) return ([double]$Node.X + [double]$Node.W / 2.0) }
function Get-CenterY { param($Node) return ([double]$Node.Y + [double]$Node.H / 2.0) }
function Get-UniqueNodes {
    param($List)
    $seen = @{}; $out = @()
    foreach ($n in $List) { if ($null -eq $n -or $seen.ContainsKey([int]$n.Id)) { continue }; $seen[[int]$n.Id] = $true; $out += $n }
    return $out
}

# ---------------- matchers ----------------
function Find-ByRule {
    param($Rule, $Index, $Scope)
    $types = @($Rule.ControlTypes)
    $hits = @()
    switch ($Rule.Type) {
        'Id' { foreach ($n in $Scope) { if ($n.AutomationId -ceq $Rule.Id -and ($types.Count -eq 0 -or $types -contains $n.ControlType)) { $hits += $n } } }
        'Name' { foreach ($n in $Scope) { if (($types -contains $n.ControlType) -and ([string]$n.Name -match $Rule.NameRegex)) { $hits += $n } } }
        'ClassToken' { foreach ($n in $Scope) { if (($types -contains $n.ControlType) -and ((' ' + [string]$n.ClassName + ' ') -match $Rule.ClassRegex)) { $hits += $n } } }
        'LabelRight' {
            foreach ($l in @($Scope | Where-Object { $_.ControlType -eq 'Text' -and ([string]$_.Name -match $Rule.LabelRegex) -and (Test-HasRect $_) })) {
                $lcy = Get-CenterY $l; $lr = [double]$l.X + [double]$l.W; $best = $null; $bg = 1e9
                foreach ($n in $Scope) {
                    if (-not ($types -contains $n.ControlType) -or -not (Test-HasRect $n)) { continue }
                    if ([math]::Abs((Get-CenterY $n) - $lcy) -gt ([math]::Max([double]$n.H, [double]$l.H) / 2.0)) { continue }
                    $gap = [double]$n.X - $lr
                    if ($gap -lt -4 -or $gap -gt 420) { continue }
                    if ($gap -lt $bg) { $bg = $gap; $best = $n }
                }
                if ($best) { $hits += $best }
            }
        }
        'LabelInside' {
            # MUI outlined inputs draw their label on/inside the input border.
            $pad = 14; if ($Rule.Pad) { $pad = [int]$Rule.Pad }
            foreach ($l in @($Scope | Where-Object { $_.ControlType -eq 'Text' -and ([string]$_.Name -match $Rule.LabelRegex) -and (Test-HasRect $_) })) {
                $cx = Get-CenterX $l; $cy = Get-CenterY $l; $best = $null; $ba = 1e12
                foreach ($n in $Scope) {
                    if (-not ($types -contains $n.ControlType) -or -not (Test-HasRect $n)) { continue }
                    if ($cx -lt ([double]$n.X - $pad) -or $cx -gt ([double]$n.X + [double]$n.W + $pad)) { continue }
                    if ($cy -lt ([double]$n.Y - $pad) -or $cy -gt ([double]$n.Y + [double]$n.H + $pad)) { continue }
                    $a = [double]$n.W * [double]$n.H
                    if ($a -lt $ba) { $ba = $a; $best = $n }
                }
                if ($best) { $hits += $best }
            }
        }
        'LabelContainer' {
            $max = 4; if ($Rule.MaxUp) { $max = [int]$Rule.MaxUp }
            $ids = @{}; foreach ($n in $Scope) { $ids[[int]$n.Id] = $true }
            foreach ($l in @($Scope | Where-Object { $_.ControlType -eq 'Text' -and ([string]$_.Name -match $Rule.LabelRegex) })) {
                foreach ($a in @(Get-AncestorNodes -Index $Index -Node $l -Max $max)) {
                    $c = @(Get-DescendantNodes -Index $Index -Id ([int]$a.Id) | Where-Object { ($types -contains $_.ControlType) -and $ids.ContainsKey([int]$_.Id) })
                    if ($c.Count -ge 1) { $hits += $c; break }
                }
            }
        }
        'NamedGroupChild' {
            foreach ($g in @($Scope | Where-Object { [string]$_.Name -match $Rule.GroupNameRegex })) {
                $hits += @(Get-DescendantNodes -Index $Index -Id ([int]$g.Id) | Where-Object { $types -contains $_.ControlType })
            }
        }
        'TextBelowLabel' {
            foreach ($l in @($Scope | Where-Object { $_.ControlType -eq 'Text' -and ([string]$_.Name -match $Rule.LabelRegex) -and (Test-HasRect $_) })) {
                $best = $null; $bd = 1e9
                foreach ($n in $Scope) {
                    if ($n.ControlType -ne 'Text' -or $n.Id -eq $l.Id -or -not (Test-HasRect $n)) { continue }
                    $dy = [double]$n.Y - ([double]$l.Y + [double]$l.H)
                    if ($dy -lt -2 -or $dy -gt 60 -or [math]::Abs([double]$n.X - [double]$l.X) -gt 40) { continue }
                    if ($dy -lt $bd) { $bd = $dy; $best = $n }
                }
                if ($best) { $hits += $best }
            }
        }
        'FormTitle' {
            foreach ($t in @($Scope | Where-Object { [string]$_.Name -eq 'Transaction form title' })) {
                $hits += @(Get-DescendantNodes -Index $Index -Id ([int]$t.Id) | Where-Object { $_.ControlType -eq 'Text' -and ([string]$_.Name -match $Rule.TitleRegex) })
            }
        }
    }
    return @(Get-UniqueNodes -List $hits)
}

function Get-RuleText {
    param($Rule)
    switch ($Rule.Type) {
        'Id' { return ('AutomationId = ' + $Rule.Id) }
        'Name' { return ('Name ~ ' + $Rule.NameRegex) }
        'ClassToken' { return ('class ~ ' + $Rule.ClassRegex.Trim()) }
        'LabelRight' { return ('right of label ~ ' + $Rule.LabelRegex) }
        'LabelInside' { return ('label inside border ~ ' + $Rule.LabelRegex) }
        'LabelContainer' { return ('same container as label ~ ' + $Rule.LabelRegex) }
        'NamedGroupChild' { return ('inside group ~ ' + $Rule.GroupNameRegex) }
        'TextBelowLabel' { return ('text below label ~ ' + $Rule.LabelRegex) }
        'FormTitle' { return ('form title ~ ' + $Rule.TitleRegex) }
    }
    return '?'
}

# ---------------- classification ----------------
$script:VolatileIdRegex = '^(radix-|react-autowhatever|mui-|:r[0-9a-z]+:|jss)|^id-\d{6,}$|^\d+$'
$script:StateDependentIds = @('submitSend', 'generateEinvoice')
$script:StableIds = @('salePurchasePartyDropdown', 'salePurchasePartyDropdown-expCatergory', 'search-box-placeOfSupply', 'btn-sale-form-add-row',
    'submit', 'submitPrint', 'submitNew', 'generateEWB', 'settingIcon', 'upload-bill-cta', 'itc-gst-expense-creation-switch-button',
    'add-edit-party-dialog-title', 'partyName', 'gstin', 'phoneNo', 'gstTypeDropDown', 'search-box-stateDropDown', 'emailId',
    'add-edit-party-dialog-tab-0', 'add-edit-party-dialog-tab-1', 'add-edit-party-dialog-tab-2', 'saveBtn', 'saveAndNewBtn', 'settingBtn', 'close',
    'productToServiceToggle', 'itemName', 'itemHSN', 'itemCategory', 'itemCode', 'stockTab', 'itemSalePrice', 'itemSalePriceTax',
    'discountOnSalePrice', 'itemDiscountType', 'itemPurchasePrice', 'itemPurchasePriceTax', 'itemTaxRate', 'saveItemBtn',
    'saveAndNewItemFormBtn', 'formCloseIcon', 'itemAdjustmentStockToggle', 'closeAdjustmentDialog')
$script:StableIdRegex = '^(salePurchaseItemDropdown|qty|priceUnit|discountAmount|taxAmount|amount)\d+$|^search-box-taxPercent\d+$|^ddUnitInput-\d+-\d+$|^ddInputDownArrow-\d+-\d+$'

function Get-IdReliability {
    param([string]$Id)
    if ($Id -eq '') { return 'none' }
    if ($Id -match $script:VolatileIdRegex) { return 'volatile' }
    if ($script:StateDependentIds -contains $Id) { return 'state-dependent' }
    if ($script:StableIds -contains $Id -or $Id -match $script:StableIdRegex) { return 'stable (observed in audit)' }
    return 'unobserved'
}

# Safety class -> action policy. Having an AutomationId never makes a control safe.
function Get-ActionPolicy {
    param([string]$Safety)
    switch ($Safety) {
        'display' { return 'READ-ONLY' }
        'structure' { return 'READ-ONLY' }
        'entry' { return 'FUTURE-INPUT-CANDIDATE (approval needed)' }
        'selector' { return 'FUTURE-INPUT-CANDIDATE (approval needed)' }
        'toggle' { return 'FUTURE-INPUT-CANDIDATE (approval needed)' }
        'navigation' { return 'NAVIGATION-ONLY (approval needed)' }
        'discard' { return 'DENY (discards the form)' }
        'commit' { return 'DENY (saves / prints / shares / sends)' }
        'settings' { return 'DENY (changes configuration)' }
        'external' { return 'DENY (opens file picker / external flow)' }
        'onboarding' { return 'DENY (changes onboarding state)' }
    }
    return 'DENY (unclassified)'
}

function Get-UsefulPatterns {
    param($Node)
    $u = @()
    if (Test-HasPattern $Node 'Value') { $ro = Get-DetailValue $Node 'Value.IsReadOnly'; if ($ro -eq 'True') { $u += 'Value(ro)' } elseif ($ro -eq 'False') { $u += 'Value(rw)' } else { $u += 'Value' } }
    if (Test-HasPattern $Node 'Invoke') { $u += 'Invoke' }
    if (Test-HasPattern $Node 'ExpandCollapse') { $u += ('ExpandCollapse(' + (Get-DetailValue $Node 'ExpandCollapse.State') + ')') }
    if (Test-HasPattern $Node 'Toggle') { $u += ('Toggle(' + (Get-DetailValue $Node 'Toggle.State') + ')') }
    if (Test-HasPattern $Node 'Selection') { $u += 'Selection' }
    if (Test-HasPattern $Node 'SelectionItem') { $u += 'SelectionItem' }
    if (Test-HasPattern $Node 'Grid') { $u += ('Grid(' + (Get-DetailValue $Node 'Grid.Rows') + ')') }
    if (Test-HasPattern $Node 'Text') { $u += 'Text' }
    return ($u -join ' ')
}

function Get-DisplayText {
    param($Spec, $Index, $Node)
    if (-not $Spec.DisplayText) { return '' }
    if ($Spec.DisplayText -eq 'Name') { return (Protect-Text -Text $Node.Name) }
    $parts = @()
    foreach ($d in @(Get-DescendantNodes -Index $Index -Id ([int]$Node.Id))) {
        if ($d.ControlType -ne 'Text') { continue }
        $t = [string]$d.Name
        if ($t.Trim() -eq '' -or $t -eq 'Balance') { continue }
        $parts += (Protect-Text -Text $t)
    }
    return ($parts -join ' ')
}

function New-FieldRecord {
    param([string]$Module, $Spec, [string]$Key, [string]$Row, [string]$Strategy, $Hits, [string]$BlockReason)
    $notes = @()
    if ($Spec.Note) { $notes += $Spec.Note }
    $count = @($Hits).Count
    $status = ''
    if ($count -eq 1) { $status = 'FOUND' }
    elseif ($count -gt 1) { $status = 'AMBIGUOUS'; $notes += 'More than one match - STOP, do not guess.' }
    elseif ($Spec.MenuOnly) { $status = 'UNVERIFIED'; $notes += 'Exists only while the Save-or-share menu is open (opening it needs a click).' }
    elseif ($BlockReason) { $status = 'UNVERIFIED'; $notes += $BlockReason }
    elseif ($Spec.Conditional) { $status = 'NOT-PRESENT'; $notes += ('Conditional: ' + $Spec.Conditional) }
    elseif ($Spec.Required) { $status = 'MISSING' }
    else { $status = 'NOT-FOUND' }
    $rec = [ordered]@{ Module = $Module; Key = $Key; Label = $Spec.Label; Row = $Row; Required = [bool]$Spec.Required; Status = $status; MatchCount = $count
        Strategy = $Strategy; Safety = $Spec.Safety; ActionPolicy = (Get-ActionPolicy -Safety $Spec.Safety); Evidence = $Spec.Evidence
        ControlType = ''; AutomationId = ''; IdReliability = ''; Name = ''; NameCheck = ''; Enabled = $null; Offscreen = $null; HasFocus = $null
        Patterns = ''; MissingPatterns = ''; ValueState = ''; DisplayText = ''; Rect = ''; NodeId = $null; AllMatches = ''; Notes = '' }
    if ($count -ge 1) {
        $n = @($Hits)[0]
        $rec.ControlType = $n.ControlType; $rec.AutomationId = [string]$n.AutomationId; $rec.IdReliability = Get-IdReliability -Id ([string]$n.AutomationId)
        $rec.Name = Protect-Text -Text $n.Name -AllowRegex $Spec.AllowNameRegex
        if ($Spec.ExpectedName) {
            if ([string]$n.Name -match $Spec.ExpectedName) { $rec.NameCheck = 'ok' } else { $rec.NameCheck = 'MISMATCH'; $notes += 'Name differs from the expected label: ID may have changed meaning - STOP.' }
        }
        $rec.Enabled = $n.Enabled; $rec.Offscreen = $n.Offscreen; $rec.HasFocus = $n.HasKeyboardFocus
        $rec.Patterns = Get-UsefulPatterns -Node $n
        $miss = @(); foreach ($p in @($Spec.ExpectedPatterns)) { if ($p -and -not (Test-HasPattern $n $p)) { $miss += $p } }
        $rec.MissingPatterns = ($miss -join ' ')
        if (Test-HasPattern $n 'Value') { $rec.ValueState = Get-ValueState -Node $n }
        $rec.DisplayText = Get-DisplayText -Spec $Spec -Index $script:CurrentIndex -Node $n
        if (Test-HasRect $n) { $rec.Rect = ('{0},{1} {2}x{3}' -f $n.X, $n.Y, $n.W, $n.H) }
        $rec.NodeId = $n.Id
        if ($rec.IdReliability -eq 'volatile') { $notes += 'AutomationId is runtime-generated - locate by label instead.' }
        if ($rec.IdReliability -eq 'state-dependent') { $notes += 'AutomationId changes meaning with form state - never locate by ID alone.' }
        if ($n.Enabled -eq $false) { $notes += 'Disabled.' }
    }
    if ($count -gt 1) {
        $m = @(); foreach ($h in $Hits) { $m += ('#' + $h.Id + ' ' + $h.ControlType + ' id=' + $h.AutomationId + ' @' + $h.X + ',' + $h.Y) }
        $rec.AllMatches = ($m -join ' | ')
    }
    $rec.Notes = ($notes -join ' ')
    return [pscustomobject]$rec
}

function Resolve-FieldSpec {
    param([string]$Module, $Spec, $Index, $Scope, [string]$BlockReason)
    $hits = @(); $strategy = ''
    foreach ($rule in @($Spec.Find)) {
        $s = $Scope; if ($Spec.Scope -eq 'Global') { $s = $Index.All }
        $h = @(Find-ByRule -Rule $rule -Index $Index -Scope $s)
        $strategy = (Get-RuleText -Rule $rule) + ' [' + (@($rule.ControlTypes) -join '/') + ']'
        if ($h.Count -ge 1) { $hits = $h; break }
    }
    if (@($Spec.Find).Count -gt 1 -and $hits.Count -eq 0) { $strategy = 'tried ' + @($Spec.Find).Count + ' rules; last: ' + $strategy }
    return (New-FieldRecord -Module $Module -Spec $Spec -Key $Spec.Key -Row '' -Strategy $strategy -Hits $hits -BlockReason $BlockReason)
}

function Get-ModuleRows {
    param([string]$Module, $Columns, $Index, $Scope, [string]$BlockReason)
    $idx = @{}
    foreach ($n in $Scope) {
        foreach ($c in $Columns) {
            if (-not $c.IdRegex) { continue }
            $rx = $c.IdRegex -replace '\{N\}', '(\d+)'
            $m = [regex]::Match([string]$n.AutomationId, $rx)
            if ($m.Success) { $idx[[int]$m.Groups[1].Value] = $true }
        }
    }
    $rowNums = @($idx.Keys | Sort-Object)
    $records = @(); $summ = @()
    foreach ($rowNum in $rowNums) {
        $found = @{}
        foreach ($c in $Columns) {
            $hits = @(); $strategy = ''
            if ($c.IdRegex) {
                $rx = $c.IdRegex -replace '\{N\}', [string]$rowNum
                $strategy = 'AutomationId ~ ' + $rx
                foreach ($n in $Scope) { if (([string]$n.AutomationId -cmatch $rx) -and (@($c.ControlTypes) -contains $n.ControlType)) { $hits += $n } }
            }
            elseif ($c.Position -eq 'BetweenRateAndDiscountAmount') {
                $strategy = 'position: Edit between priceUnit' + $rowNum + ' and discountAmount' + $rowNum + ' (no AutomationId)'
                $rate = $found['rate']; $disc = $null
                foreach ($n in $Scope) { if ([string]$n.AutomationId -ceq ('discountAmount' + $rowNum)) { $disc = $n } }
                if ($rate -and $disc -and (Test-HasRect $rate) -and (Test-HasRect $disc)) {
                    $cy = Get-CenterY $rate
                    foreach ($n in $Scope) {
                        if ($n.ControlType -ne 'Edit' -or -not (Test-HasRect $n) -or [string]$n.AutomationId -ne '') { continue }
                        if ([math]::Abs((Get-CenterY $n) - $cy) -gt ([double]$rate.H / 2.0)) { continue }
                        if ([double]$n.X -ge ([double]$rate.X + [double]$rate.W - 4) -and ([double]$n.X + [double]$n.W) -le ([double]$disc.X + 4)) { $hits += $n }
                    }
                }
            }
            if (@($hits).Count -eq 1) { $found[$c.Key] = @($hits)[0] }
            $records += New-FieldRecord -Module $Module -Spec $c -Key ('row' + $rowNum + '.' + $c.Key) -Row ([string]$rowNum) -Strategy $strategy -Hits $hits -BlockReason $BlockReason
        }
        $anchor = $found['item']; $mis = @()
        if ($anchor -and (Test-HasRect $anchor)) {
            foreach ($k in $found.Keys) { $nn = $found[$k]; if ((Test-HasRect $nn) -and [math]::Abs((Get-CenterY $nn) - (Get-CenterY $anchor)) -gt ([double]$anchor.H / 2.0)) { $mis += $k } }
        }
        $req = @(); foreach ($c in $Columns) { if ($c.Required -and -not $found.ContainsKey($c.Key)) { $req += $c.Key } }
        $summ += [pscustomobject]@{ Module = $Module; Row = $rowNum; ColumnsFound = $found.Count; ColumnsExpected = @($Columns).Count; MissingRequired = ($req -join ' '); Misaligned = ($mis -join ' ') }
    }
    $gaps = @()
    if ($rowNums.Count -gt 0) { for ($i = 0; $i -le ($rowNums | Measure-Object -Maximum).Maximum; $i++) { if (-not $idx.ContainsKey($i)) { $gaps += $i } } }
    return [pscustomobject]@{ Records = $records; Rows = $summ; RowNumbers = $rowNums; Gaps = $gaps }
}

# Every actionable control inside the module that no spec explains is listed and denied.
function Get-UnclassifiedActionables {
    param([string]$Module, $Scope, $Records)
    $known = @{}; foreach ($r in $Records) { if ($null -ne $r.NodeId) { $known[[int]$r.NodeId] = $true } }
    $out = @()
    foreach ($n in $Scope) {
        if ($known.ContainsKey([int]$n.Id)) { continue }
        if ($n.ControlType -in @('Text', 'Document', 'Pane')) { continue }
        $act = (Test-HasPattern $n 'Invoke') -or (Test-HasPattern $n 'Toggle') -or (Test-HasPattern $n 'ExpandCollapse') -or (Test-HasPattern $n 'SelectionItem') -or ($n.ControlType -eq 'Edit')
        if (-not $act) { continue }
        if ($n.ControlType -eq 'Group' -and [string]$n.Name -eq '' -and [string]$n.AutomationId -eq '') { continue }
        if ($n.ControlType -eq 'ComboBox' -and [string]$n.Name -eq '') { continue }   # MUI wrapper of an already-listed Edit
        $out += [pscustomobject]@{ Module = $Module; NodeId = $n.Id; ControlType = $n.ControlType; Name = (Protect-Text -Text $n.Name); AutomationId = $n.AutomationId
            Patterns = (Get-UsefulPatterns -Node $n); ActionPolicy = 'DENY (unclassified)' }
    }
    return $out
}
