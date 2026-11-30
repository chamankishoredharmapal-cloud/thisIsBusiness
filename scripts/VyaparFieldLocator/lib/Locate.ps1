# Locate.ps1 - pure analysis of captured node records. No UI Automation calls at all here,
# so the same code runs on live captures and on VyaparExplorer JSON (offline tests).

function New-NodeIndex {
    param($Nodes)
    $byId = @{}
    $kids = @{}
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
        if ($Index.Kids.ContainsKey($cur)) {
            foreach ($c in $Index.Kids[$cur]) { $out.Add($c); $stack.Push([int]$c.Id) }
        }
    }
    return $out.ToArray()
}

function Get-AncestorNodes {
    param($Index, $Node, [int]$Max = 80)
    $out = @()
    $p = [int]$Node.ParentId
    $i = 0
    while ($p -ge 0 -and $Index.ById.ContainsKey($p) -and $i -lt $Max) {
        $a = $Index.ById[$p]
        $out += $a
        $p = [int]$a.ParentId
        $i++
    }
    return $out
}

function Test-HasPattern {
    param($Node, [string]$Name)
    return ([string]$Node.Patterns -match ('(^|;)' + [regex]::Escape($Name) + '(;|$)'))
}

function Get-DetailValue {
    param($Node, [string]$Key)
    foreach ($part in ([string]$Node.PatternDetail -split ';')) {
        if ($part -like ($Key + '=*')) { return $part.Substring($Key.Length + 1) }
    }
    return $null
}

function Test-HasRect {
    param($Node)
    return ($null -ne $Node.W -and $null -ne $Node.H -and [double]$Node.W -gt 0 -and [double]$Node.H -gt 0)
}

function Get-CenterY {
    param($Node)
    return ([double]$Node.Y + ([double]$Node.H / 2.0))
}

function Get-UniqueNodes {
    param($List)
    $seen = @{}
    $out = @()
    foreach ($n in $List) {
        if ($null -eq $n) { continue }
        if ($seen.ContainsKey([int]$n.Id)) { continue }
        $seen[[int]$n.Id] = $true
        $out += $n
    }
    return $out
}

# ---------------- form state ----------------

function Get-FormContext {
    param($Index)
    $all = $Index.All
    $dialogs = @($all | Where-Object { $_.ControlType -eq 'Window' -and ([string]$_.ClassName -match 'MuiDialog-paper') })
    $scope = $all
    $scopeNote = 'whole window (no MuiDialog found)'
    if ($dialogs.Count -ge 1) {
        $d = $dialogs[$dialogs.Count - 1]
        $scope = @(Get-DescendantNodes -Index $Index -Id ([int]$d.Id))
        $scopeNote = 'MuiDialog-paper window node ' + $d.Id
        if ($dialogs.Count -gt 1) { $scopeNote += ' (LAST of ' + $dialogs.Count + ' dialogs - another dialog may be open)' }
    }

    $popups = @()
    foreach ($n in $all) {
        $cls = [string]$n.ClassName
        $kind = ''
        if ($n.AutomationId -eq 'action-menu') { $kind = 'Save-or-share menu' }
        elseif ($cls -match 'MuiPopover-root|MuiMenu-paper|MuiPopover-paper|MuiPopper|MuiPickersPopper|react-datepicker') { $kind = 'Popover / menu' }
        elseif ($n.ControlType -eq 'Menu' -and -not $n.Offscreen -and (Test-HasRect $n)) { $kind = 'Menu' }
        elseif ($cls -match 'react-autosuggest__suggestions-container' -and (Test-HasRect $n)) {
            $items = @(Get-DescendantNodes -Index $Index -Id ([int]$n.Id) | Where-Object { $_.ControlType -eq 'ListItem' -and (Test-HasRect $_) })
            if ($items.Count -gt 0) { $kind = 'Autosuggest list' }
        }
        if ($kind -eq '') { continue }
        $items = @(Get-DescendantNodes -Index $Index -Id ([int]$n.Id) | Where-Object { $_.ControlType -eq 'MenuItem' -or $_.ControlType -eq 'ListItem' })
        $names = @()
        foreach ($i in $items) { $names += (Protect-Text -Text $i.Name) }
        $popups += [pscustomobject]@{ NodeId = $n.Id; Kind = $kind; ControlType = $n.ControlType; AutomationId = $n.AutomationId; ItemCount = $items.Count; Items = ($names -join ' | ') }
    }
    # nested popover parts (root + paper + list) describe one popup: keep the outermost of each chain
    $popIds = @{}
    foreach ($p in $popups) { $popIds[[int]$p.NodeId] = $true }
    $outer = @()
    foreach ($p in $popups) {
        $isInner = $false
        foreach ($a in (Get-AncestorNodes -Index $Index -Node $Index.ById[[int]$p.NodeId])) { if ($popIds.ContainsKey([int]$a.Id)) { $isInner = $true; break } }
        if (-not $isInner) { $outer += $p }
    }

    $party = @($scope | Where-Object { $_.AutomationId -ceq 'salePurchasePartyDropdown' })
    $tab = @($all | Where-Object { $_.ControlType -eq 'Text' -and ([string]$_.Name -match '^[A-Za-z /-]+ #\d+$') })
    $state = 'SaleFormNotDetected'
    if ($dialogs.Count -ge 1 -and $party.Count -ge 1) { $state = 'SaleFormVisible' }
    elseif ($outer.Count -gt 0) { $state = 'FormHiddenByPopup' }

    $focused = $null
    foreach ($n in $all) {
        if ($n.PSObject.Properties['HasKeyboardFocus'] -and $n.HasKeyboardFocus -eq $true) { $focused = $n }
    }
    return [pscustomobject]@{
        State      = $state
        Dialogs    = $dialogs.Count
        Scope      = $scope
        ScopeNote  = $scopeNote
        Popups     = $outer
        FormTab    = $(if ($tab.Count -gt 0) { [string]$tab[0].Name } else { '' })
        Focused    = $focused
    }
}

# ---------------- matching ----------------

function Find-SpecMatches {
    param($Spec, $Index, $Scope)
    $f = $Spec.Find
    $types = @($f.ControlTypes)
    $hits = @()
    switch ($f.Type) {
        'Id' {
            foreach ($n in $Scope) { if ($n.AutomationId -ceq $f.Id -and ($types -contains $n.ControlType)) { $hits += $n } }
        }
        'Name' {
            foreach ($n in $Scope) { if (($types -contains $n.ControlType) -and ([string]$n.Name -match $f.NameRegex)) { $hits += $n } }
        }
        'ClassToken' {
            foreach ($n in $Scope) { if (($types -contains $n.ControlType) -and ((' ' + [string]$n.ClassName + ' ') -match $f.ClassRegex)) { $hits += $n } }
        }
        'LabelRight' {
            $labels = @($Scope | Where-Object { $_.ControlType -eq 'Text' -and ([string]$_.Name -match $f.LabelRegex) -and (Test-HasRect $_) })
            foreach ($l in $labels) {
                $lcy = Get-CenterY $l
                $lright = [double]$l.X + [double]$l.W
                $best = $null; $bestGap = 1e9
                foreach ($n in $Scope) {
                    if (-not ($types -contains $n.ControlType)) { continue }
                    if (-not (Test-HasRect $n)) { continue }
                    $tol = [math]::Max([double]$n.H, [double]$l.H) / 2.0
                    if ([math]::Abs((Get-CenterY $n) - $lcy) -gt $tol) { continue }
                    $gap = [double]$n.X - $lright
                    if ($gap -lt -4 -or $gap -gt 400) { continue }
                    if ($gap -lt $bestGap) { $bestGap = $gap; $best = $n }
                }
                if ($best) { $hits += $best }
            }
        }
        'LabelContainer' {
            $max = 4
            if ($f.MaxUp) { $max = [int]$f.MaxUp }
            $scopeIds = @{}
            foreach ($n in $Scope) { $scopeIds[[int]$n.Id] = $true }
            $labels = @($Scope | Where-Object { $_.ControlType -eq 'Text' -and ([string]$_.Name -match $f.LabelRegex) })
            foreach ($l in $labels) {
                $anc = @(Get-AncestorNodes -Index $Index -Node $l -Max $max)
                foreach ($a in $anc) {
                    $c = @(Get-DescendantNodes -Index $Index -Id ([int]$a.Id) | Where-Object { ($types -contains $_.ControlType) -and $scopeIds.ContainsKey([int]$_.Id) })
                    if ($c.Count -ge 1) { $hits += $c; break }
                }
            }
        }
        'NamedGroupChild' {
            $groups = @($Scope | Where-Object { [string]$_.Name -match $f.GroupNameRegex })
            foreach ($g in $groups) {
                $hits += @(Get-DescendantNodes -Index $Index -Id ([int]$g.Id) | Where-Object { $types -contains $_.ControlType })
            }
        }
    }
    return @(Get-UniqueNodes -List $hits)
}

function Get-IdReliability {
    param($Node, [string]$SpecFindType)
    $id = [string]$Node.AutomationId
    if ($id -eq '') { return 'none (no AutomationId)' }
    if ($id -match $script:VolatileIdRegex) { return 'volatile (runtime-generated)' }
    if ($script:StateDependentIds -contains $id) { return 'state-dependent' }
    if ($script:ObservedStableIds -contains $id -or $id -match $script:ObservedStableIdRegex) { return 'stable (observed)' }
    return 'unobserved (not in explorer evidence)'
}

function Get-UsefulPatterns {
    param($Node)
    $u = @()
    if (Test-HasPattern $Node 'Value') {
        $ro = Get-DetailValue $Node 'Value.IsReadOnly'
        if ($ro -eq 'True') { $u += 'Value(read-only)' } elseif ($ro -eq 'False') { $u += 'Value(writable)' } else { $u += 'Value' }
    }
    if (Test-HasPattern $Node 'Invoke') { $u += 'Invoke' }
    if (Test-HasPattern $Node 'ExpandCollapse') { $u += ('ExpandCollapse(' + (Get-DetailValue $Node 'ExpandCollapse.State') + ')') }
    if (Test-HasPattern $Node 'Toggle') { $u += ('Toggle(' + (Get-DetailValue $Node 'Toggle.State') + ')') }
    if (Test-HasPattern $Node 'Selection') { $u += 'Selection' }
    if (Test-HasPattern $Node 'SelectionItem') { $u += 'SelectionItem' }
    if (Test-HasPattern $Node 'Grid') { $u += ('Grid(' + (Get-DetailValue $Node 'Grid.Rows') + ')') }
    if (Test-HasPattern $Node 'Table') { $u += 'Table' }
    if (Test-HasPattern $Node 'Text') { $u += 'Text' }
    return ($u -join ' ')
}

function Get-DisplayText {
    param($Spec, $Index, $Node)
    if (-not $Spec.DisplayText) { return '' }
    if ($Spec.DisplayText -eq 'Name') { return (Protect-Text -Text $Node.Name) }
    $parts = @()
    foreach ($d in (Get-DescendantNodes -Index $Index -Id ([int]$Node.Id))) {
        if ($d.ControlType -ne 'Text') { continue }
        $t = [string]$d.Name
        if ($t -eq '' -or $t -eq 'Balance' -or $t -eq ' ') { continue }
        $parts += (Protect-Text -Text $t)
    }
    return ($parts -join ' ')
}

function New-ControlRecord {
    param($Spec, [string]$Key, [string]$Label, [string]$Category, [string]$Row, [bool]$Required,
          [string]$Strategy, $Hits, $Ctx, $Index, [string[]]$ExpectedPatterns, [string]$ExtraNote)
    $notes = @()
    if ($Spec -and $Spec.Note) { $notes += $Spec.Note }
    if ($ExtraNote) { $notes += $ExtraNote }
    $count = @($Hits).Count
    $status = ''
    if ($count -eq 1) { $status = 'FOUND' }
    elseif ($count -gt 1) { $status = 'DUPLICATE' }
    else {
        if ($Spec -and $Spec.MenuOnly) {
            $status = 'UNVERIFIED'
            $notes += 'Only exists while the Save-or-share menu is open; opening it needs a click, which this tool never does.'
        }
        elseif ($Ctx.State -eq 'FormHiddenByPopup') {
            $status = 'UNVERIFIED'
            $notes += 'A popup/menu is open and hides the form from UI Automation. Close it manually (Esc) and rerun.'
        }
        elseif ($Ctx.State -eq 'SaleFormNotDetected') { $status = 'NO-FORM' }
        elseif ($Spec -and $Spec.Conditional) { $status = 'NOT-PRESENT'; $notes += ('Conditional: ' + $Spec.Conditional) }
        else { $status = 'MISSING' }
    }
    $n = $null
    if ($count -ge 1) { $n = @($Hits)[0] }
    $rec = [ordered]@{
        Key = $Key; Label = $Label; Category = $Category; Row = $Row; Required = $Required
        Status = $status; MatchCount = $count; Strategy = $Strategy; Danger = [bool]($Spec -and $Spec.Danger)
        ControlType = ''; AutomationId = ''; IdReliability = ''; Name = ''; NameCheck = ''
        StableClass = ''; Enabled = $null; Offscreen = $null; HasFocus = $null
        UsefulPatterns = ''; MissingExpectedPatterns = ''; ValueState = ''; DisplayText = ''
        Rect = ''; NodeId = $null; AllMatches = ''; Notes = ''
    }
    if ($n) {
        $rec.ControlType = $n.ControlType
        $rec.AutomationId = [string]$n.AutomationId
        $rec.IdReliability = Get-IdReliability -Node $n
        $allow = $null
        if ($Spec -and $Spec.AllowNameRegex) { $allow = $Spec.AllowNameRegex }
        $rec.Name = Protect-Text -Text $n.Name -AllowRegex $allow
        if ($Spec -and $Spec.ExpectedName) {
            if ([string]$n.Name -match $Spec.ExpectedName) { $rec.NameCheck = 'ok' }
            else { $rec.NameCheck = 'MISMATCH'; $notes += 'AutomationId found but Name does not match the expected label: the ID may have been reused or changed meaning.' }
        }
        $rec.StableClass = Get-StableClassTokens -ClassName $n.ClassName
        $rec.Enabled = $n.Enabled
        $rec.Offscreen = $n.Offscreen
        if ($n.PSObject.Properties['HasKeyboardFocus']) { $rec.HasFocus = $n.HasKeyboardFocus }
        $rec.UsefulPatterns = Get-UsefulPatterns -Node $n
        $miss = @()
        foreach ($p in $ExpectedPatterns) { if (-not (Test-HasPattern $n $p)) { $miss += $p } }
        $rec.MissingExpectedPatterns = ($miss -join ' ')
        if (Test-HasPattern $n 'Value') { $rec.ValueState = Get-ValueState -Node $n }
        if ($Spec) { $rec.DisplayText = Get-DisplayText -Spec $Spec -Index $Index -Node $n }
        if (Test-HasRect $n) { $rec.Rect = ('{0},{1} {2}x{3}' -f $n.X, $n.Y, $n.W, $n.H) }
        $rec.NodeId = $n.Id
        if ($rec.IdReliability -like 'state-dependent*') { $notes += ('AutomationId "' + $n.AutomationId + '" is state-dependent; do not locate this control by ID.') }
        if ($rec.IdReliability -like 'volatile*') { $notes += 'AutomationId is runtime-generated; do not use it as a locator.' }
        if ($n.Offscreen) { $notes += 'Element is offscreen (scrolled out of view) - still readable.' }
    }
    if ($count -gt 1) {
        $m = @()
        foreach ($h in $Hits) { $m += ('#' + $h.Id + ' ' + $h.ControlType + ' id=' + $h.AutomationId + ' @' + $h.X + ',' + $h.Y) }
        $rec.AllMatches = ($m -join ' | ')
    }
    $rec.Notes = ($notes -join ' ')
    return [pscustomobject]$rec
}

function Get-RowRecords {
    param($Index, $Ctx)
    $scope = $Ctx.Scope
    $idx = @{}
    foreach ($n in $scope) {
        foreach ($r in $script:RowIndexRegexes) {
            $m = [regex]::Match([string]$n.AutomationId, $r)
            if ($m.Success) { $idx[[int]$m.Groups[1].Value] = $true }
        }
    }
    $rows = @($idx.Keys | Sort-Object)
    $records = @()
    $rowSummaries = @()
    foreach ($rowNum in $rows) {
        $found = @{}
        foreach ($col in $script:RowColumns) {
            $hits = @()
            $strategy = ''
            if ($col.IdRegex) {
                $rx = $col.IdRegex -replace '\{N\}', [string]$rowNum
                $strategy = 'AutomationId ~ ' + $rx
                foreach ($n in $scope) { if (([string]$n.AutomationId -cmatch $rx) -and ($col.ControlTypes -contains $n.ControlType)) { $hits += $n } }
            }
            elseif ($col.Position -eq 'BetweenRateAndDiscountAmount') {
                $strategy = 'position: Edit between priceUnit' + $rowNum + ' and discountAmount' + $rowNum + ' on the same row (no AutomationId)'
                $rate = $found['rate']; $disc = $null
                foreach ($n in $scope) { if ([string]$n.AutomationId -ceq ('discountAmount' + $rowNum)) { $disc = $n } }
                if ($rate -and $disc -and (Test-HasRect $rate) -and (Test-HasRect $disc)) {
                    $cy = Get-CenterY $rate
                    foreach ($n in $scope) {
                        if ($n.ControlType -ne 'Edit' -or -not (Test-HasRect $n)) { continue }
                        if ([string]$n.AutomationId -ne '') { continue }
                        if ([math]::Abs((Get-CenterY $n) - $cy) -gt ([double]$rate.H / 2.0)) { continue }
                        if ([double]$n.X -ge ([double]$rate.X + [double]$rate.W - 4) -and ([double]$n.X + [double]$n.W) -le ([double]$disc.X + 4)) { $hits += $n }
                    }
                }
            }
            if (@($hits).Count -eq 1) { $found[$col.Col] = @($hits)[0] }
            $rec = New-ControlRecord -Spec $null -Key ('row' + $rowNum + '.' + $col.Col) -Label $col.Label -Category 'Lines' -Row ([string]$rowNum) `
                -Required ([bool]$col.Required) -Strategy $strategy -Hits $hits -Ctx $Ctx -Index $Index -ExpectedPatterns $col.ExpectedPatterns
            $records += $rec
        }
        # row alignment: every located column must share the item's vertical band
        $anchor = $found['item']
        $misaligned = @()
        if ($anchor -and (Test-HasRect $anchor)) {
            foreach ($k in $found.Keys) {
                $n = $found[$k]
                if (-not (Test-HasRect $n)) { continue }
                if ([math]::Abs((Get-CenterY $n) - (Get-CenterY $anchor)) -gt ([double]$anchor.H / 2.0)) { $misaligned += $k }
            }
        }
        $missingReq = @()
        foreach ($col in $script:RowColumns) { if ($col.Required -and -not $found.ContainsKey($col.Col)) { $missingReq += $col.Col } }
        $rowSummaries += [pscustomobject]@{
            Row = $rowNum; ColumnsFound = $found.Count; ColumnsExpected = $script:RowColumns.Count
            MissingRequired = ($missingReq -join ' '); Misaligned = ($misaligned -join ' ')
            Offscreen = $(if ($anchor) { $anchor.Offscreen } else { $null })
        }
    }
    # gap check: indices should be 0..max
    $gaps = @()
    if ($rows.Count -gt 0) {
        for ($i = 0; $i -le ($rows | Measure-Object -Maximum).Maximum; $i++) { if (-not $idx.ContainsKey($i)) { $gaps += $i } }
    }
    return [pscustomobject]@{ Records = $records; Rows = $rowSummaries; RowIndices = $rows; Gaps = $gaps }
}

function Get-DuplicateIds {
    param($Index)
    $c = @{}
    foreach ($n in $Index.All) {
        $id = [string]$n.AutomationId
        if ($id -eq '') { continue }
        if (-not $c.ContainsKey($id)) { $c[$id] = @() }
        $c[$id] += ($n.ControlType)
    }
    $out = @()
    foreach ($k in ($c.Keys | Sort-Object)) {
        if ($c[$k].Count -gt 1) {
            $out += [pscustomobject]@{ AutomationId = $k; Count = $c[$k].Count; ControlTypes = (($c[$k] | Sort-Object -Unique) -join ','); Volatile = ($k -match $script:VolatileIdRegex) }
        }
    }
    return $out
}

function Invoke-FieldLocate {
    param($Nodes)
    $index = New-NodeIndex -Nodes $Nodes
    $ctx = Get-FormContext -Index $index
    $controls = @()
    foreach ($spec in $script:FieldSpecs) {
        # Menus are rendered in a portal outside the form dialog, so menu-only controls search the whole tree.
        $specScope = $ctx.Scope
        if ($spec.MenuOnly) { $specScope = $index.All }
        $hits = @(Find-SpecMatches -Spec $spec -Index $index -Scope $specScope)
        $f = $spec.Find
        $strategy = switch ($f.Type) {
            'Id' { 'AutomationId = ' + $f.Id }
            'Name' { 'Name ~ ' + $f.NameRegex }
            'ClassToken' { 'class token ~ ' + $f.ClassRegex.Trim() }
            'LabelRight' { 'right of label ~ ' + $f.LabelRegex }
            'LabelContainer' { 'same container as label ~ ' + $f.LabelRegex }
            'NamedGroupChild' { 'inside group ~ ' + $f.GroupNameRegex }
        }
        $strategy += ' [' + (@($f.ControlTypes) -join '/') + ']'
        $controls += New-ControlRecord -Spec $spec -Key $spec.Key -Label $spec.Label -Category $spec.Category -Row '' `
            -Required ([bool]$spec.Required) -Strategy $strategy -Hits $hits -Ctx $ctx -Index $index -ExpectedPatterns @($spec.ExpectedPatterns)
    }
    $rowInfo = Get-RowRecords -Index $index -Ctx $ctx
    $dups = @(Get-DuplicateIds -Index $index)

    $problems = @()
    if ($ctx.State -ne 'SaleFormVisible') { $problems += ('Form state is ' + $ctx.State + ' - fields cannot all be verified.') }
    foreach ($c in ($controls + $rowInfo.Records)) {
        if ($c.Status -eq 'DUPLICATE') { $problems += ($c.Key + ': ' + $c.MatchCount + ' matches (ambiguous)') }
        if ($c.Required -and $c.Status -eq 'MISSING') { $problems += ($c.Key + ': required control MISSING') }
        if ($c.NameCheck -eq 'MISMATCH') { $problems += ($c.Key + ': ID/Name mismatch') }
    }
    if ($ctx.State -eq 'SaleFormVisible' -and $rowInfo.RowIndices.Count -eq 0) { $problems += 'No line-item rows detected.' }
    foreach ($r in $rowInfo.Rows) {
        if ($r.MissingRequired) { $problems += ('row ' + $r.Row + ': missing required column(s): ' + $r.MissingRequired) }
        if ($r.Misaligned) { $problems += ('row ' + $r.Row + ': column(s) not on the same visual row: ' + $r.Misaligned) }
    }
    if ($rowInfo.Gaps.Count -gt 0) { $problems += ('row index gap(s): ' + ($rowInfo.Gaps -join ',')) }
    foreach ($d in $dups) {
        if (-not $d.Volatile -and $d.AutomationId -notin @('titleInLeftNav', 'TXN_TYPE_SALE', 'submitSend', 'submitPrint', 'submitNew')) {
            $problems += ('AutomationId "' + $d.AutomationId + '" appears ' + $d.Count + ' times (unexpected duplicate)')
        }
    }

    $verdict = 'PASS'
    if ($problems.Count -gt 0) { $verdict = 'INCOMPLETE' }
    $focusText = ''
    if ($ctx.Focused) {
        $fk = ''
        foreach ($c in ($controls + $rowInfo.Records)) { if ($c.NodeId -eq $ctx.Focused.Id) { $fk = $c.Key } }
        $focusText = $ctx.Focused.ControlType + ' id=' + $ctx.Focused.AutomationId + $(if ($fk) { ' (' + $fk + ')' } else { '' })
    }
    return [pscustomobject]@{
        FormState    = $ctx.State
        FormTab      = $ctx.FormTab
        DialogCount  = $ctx.Dialogs
        Scope        = $ctx.ScopeNote
        Popups       = $ctx.Popups
        FocusedElement = $focusText
        Controls     = $controls
        RowControls  = $rowInfo.Records
        Rows         = $rowInfo.Rows
        RowIndices   = $rowInfo.RowIndices
        RowGaps      = $rowInfo.Gaps
        DuplicateIds = $dups
        Problems     = $problems
        Verdict      = $verdict
        NodeCount    = @($Nodes).Count
    }
}

function Compare-WithPrevious {
    param($Current, $Previous)
    $out = @()
    if (-not $Previous) { return $out }
    $prev = @{}
    foreach ($c in (@($Previous.Analysis.Controls) + @($Previous.Analysis.RowControls))) { $prev[$c.Key] = $c }
    foreach ($c in (@($Current.Controls) + @($Current.RowControls))) {
        if (-not $prev.ContainsKey($c.Key)) { continue }
        $p = $prev[$c.Key]
        if ($p.Status -eq 'FOUND' -and $c.Status -eq 'FOUND' -and [string]$p.AutomationId -ne [string]$c.AutomationId) {
            $out += [pscustomobject]@{ Key = $c.Key; Change = 'AutomationId changed'; Before = $p.AutomationId; After = $c.AutomationId }
        }
        if ($p.Status -ne $c.Status) {
            $out += [pscustomobject]@{ Key = $c.Key; Change = 'Status changed'; Before = $p.Status; After = $c.Status }
        }
    }
    return $out
}
