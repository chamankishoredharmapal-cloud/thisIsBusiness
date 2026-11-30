# Dialogs.ps1 - containers, overlays (dialogs, menus, suggestions, coach-marks), module identification,
# and the overall analysis. Pure functions over node records.

function Get-UiContainers {
    param($Index)
    $out = @()
    foreach ($n in $Index.All) {
        $cls = [string]$n.ClassName; $kind = ''
        if ($n.ControlType -eq 'Window' -and $cls -match 'MuiDialog-paper') { $kind = 'MuiDialog' }
        elseif ($n.ControlType -eq 'Window' -and $cls -match 'z-\[9999\]') { $kind = 'OverlayDialog' }
        elseif (($n.ControlType -eq 'Window' -and $cls -eq 'Chrome_WidgetWin_1' -and [int]$n.Depth -gt 0) -or $cls -match '(^|\s)dialog-shell(\s|$)') { $kind = 'ShellDialog' }
        elseif ($n.AutomationId -ceq 'addItemFormId') { $kind = 'SidePanel' }
        if ($kind -eq '') { continue }
        $out += [pscustomobject]@{ Id = [int]$n.Id; Kind = $kind; Node = $n; Scope = @(Get-DescendantNodes -Index $Index -Id ([int]$n.Id)) }
    }
    # a dialog-shell inside a nested shell window is the same dialog: keep the outermost
    $ids = @{}; foreach ($c in $out) { $ids[$c.Id] = $c }
    $final = @()
    foreach ($c in $out) {
        $inner = $false
        if ($c.Kind -eq 'ShellDialog') { foreach ($a in @(Get-AncestorNodes -Index $Index -Node $c.Node)) { if ($ids.ContainsKey([int]$a.Id) -and $ids[[int]$a.Id].Kind -eq 'ShellDialog') { $inner = $true; break } } }
        if (-not $inner) { $final += $c }
    }
    return $final
}

function Get-TextsIn { param($Scope, [int]$Max = 6) return ((@($Scope | Where-Object { $_.ControlType -eq 'Text' -and ([string]$_.Name).Trim() -ne '' } | Select-Object -First $Max | ForEach-Object { Protect-Text -Text $_.Name })) -join ' | ') }

function Get-Overlays {
    param($Index, $Containers, $ModuleContainerIds)
    $ov = @()
    $all = $Index.All
    foreach ($n in $all) {
        if ($n.AutomationId -ceq 'cnfModalConfirmBtn') {
            $t = @($all | Where-Object { $_.ControlType -eq 'Text' -and ([string]$_.Name -match 'discard|continue|delete|sure|cancel' -or [string]$_.Name -match '^Close ') } | ForEach-Object { Protect-Text -Text $_.Name })
            $ov += [pscustomobject]@{ Kind = 'ConfirmDialog (MUI)'; Blocking = $true; NodeId = [int]$n.Id; Detail = (($t | Select-Object -Unique) -join ' | '); Source = 'UIA' }
        }
    }
    $shellBtns = @($all | Where-Object { ([string]$_.ClassName) -match '(^|\s)dialog-button(\s|$)' })
    if ($shellBtns.Count -gt 0) {
        $c = @($Containers | Where-Object { $_.Kind -eq 'ShellDialog' } | Select-Object -First 1)
        $txt = ''; if ($c.Count) { $txt = Get-TextsIn -Scope $c[0].Scope }
        $ov += [pscustomobject]@{ Kind = 'ConfirmDialog (Vyapar shell)'; Blocking = $true; NodeId = [int]$shellBtns[0].Id; Detail = ('buttons: ' + ((@($shellBtns | ForEach-Object { Protect-Text -Text $_.Name })) -join '/') + '; ' + $txt); Source = 'UIA' }
    }
    $pops = @()
    foreach ($n in $all) {
        $cls = [string]$n.ClassName; $kind = ''
        if ($n.AutomationId -ceq 'action-menu') { $kind = 'Menu (Save-or-share)' }
        elseif ($cls -match 'MuiPopover-root|MuiMenu-paper|MuiPopover-paper|MuiPopper') { $kind = 'Popover / menu' }
        elseif ($cls -match '(^|\s)context-menu(\s|$)') { $kind = 'Context menu (row actions incl. Delete)' }
        elseif ($n.ControlType -eq 'Menu' -and -not $n.Offscreen -and (Test-HasRect $n)) { $kind = 'Menu' }
        if ($kind -eq '') { continue }
        $items = @(Get-DescendantNodes -Index $Index -Id ([int]$n.Id) | Where-Object { $_.ControlType -in @('MenuItem', 'ListItem') })
        $pops += [pscustomobject]@{ Kind = $kind; Blocking = $true; NodeId = [int]$n.Id; Detail = ('items=' + $items.Count + ': ' + ((@($items | Select-Object -First 8 | ForEach-Object { Protect-Text -Text $_.Name })) -join ' | ')); Source = 'UIA' }
    }
    # fallback: visible MenuItems that no detected menu explains (class names can be missing in masked trees)
    $covered = @{}
    foreach ($p in $pops) { foreach ($d in @(Get-DescendantNodes -Index $Index -Id $p.NodeId)) { $covered[[int]$d.Id] = $true } }
    $orphan = @($all | Where-Object { $_.ControlType -eq 'MenuItem' -and -not $_.Offscreen -and (Test-HasRect $_) -and -not $covered.ContainsKey([int]$_.Id) })
    if ($orphan.Count -gt 0) {
        $pops += [pscustomobject]@{ Kind = 'Menu (generic, by visible MenuItems)'; Blocking = $true; NodeId = [int]$orphan[0].ParentId
            Detail = ('items=' + $orphan.Count + ': ' + ((@($orphan | Select-Object -First 8 | ForEach-Object { Protect-Text -Text $_.Name })) -join ' | ')); Source = 'UIA' }
    }
    $popIds = @{}; foreach ($p in $pops) { $popIds[$p.NodeId] = $true }
    foreach ($p in $pops) {
        $inner = $false
        foreach ($a in @(Get-AncestorNodes -Index $Index -Node $Index.ById[$p.NodeId])) { if ($popIds.ContainsKey([int]$a.Id)) { $inner = $true; break } }
        if (-not $inner) { $ov += $p }
    }
    # Autosuggest lists: recognised by item IDs (react-autowhatever-*-section-*-item-*). The customer list's container
    # carries the class react-autosuggest__suggestions-container, the ITEM list's container has no class (seen live).
    $sItems = @($all | Where-Object { $_.ControlType -eq 'ListItem' -and [string]$_.AutomationId -like 'react-autowhatever-*-section-*-item-*' -and (Test-HasRect $_) })
    $paletteIds = @{}
    foreach ($c in $Containers) { if ($c.Kind -eq 'OverlayDialog') { foreach ($d in $c.Scope) { $paletteIds[[int]$d.Id] = $true } } }
    $sItems = @($sItems | Where-Object { -not $paletteIds.ContainsKey([int]$_.Id) })
    if ($sItems.Count -gt 0) {
        $addRow = @($sItems | Where-Object { [string]$_.Name -match '^Add (Party|Item)' }).Count
        $ov += [pscustomobject]@{ Kind = 'Suggestion list (autosuggest) open'; Blocking = $false; NodeId = [int]$sItems[0].ParentId
            Detail = ('suggestions=' + $sItems.Count + ' (names masked; ' + $addRow + ' is an "Add Party/Item" row - never select it)'); Source = 'UIA' }
    }
    $coach = @($all | Where-Object { ([string]$_.ClassName -match 'ftuModal|ftuFooterDialog') -or ($_.ControlType -eq 'Button' -and [string]$_.Name -eq 'Got It!') })
    if ($coach.Count -gt 0) { $ov += [pscustomobject]@{ Kind = 'Onboarding coach-mark'; Blocking = $false; NodeId = [int]$coach[0].Id; Detail = (Get-TextsIn -Scope @(Get-DescendantNodes -Index $Index -Id ([int]$coach[0].ParentId)) -Max 3) + ' (overlays the form, may intercept clicks; Got It! changes onboarding state)'; Source = 'UIA' } }
    foreach ($c in $Containers) {
        if ($ModuleContainerIds -contains $c.Id) { continue }
        if ($c.Kind -eq 'SidePanel') { continue }
        $ids = @($c.Scope | ForEach-Object { $_.AutomationId })
        $hasConfirm = ($ids -contains 'cnfModalConfirmBtn') -or (@($c.Scope | Where-Object { ([string]$_.ClassName) -match 'dialog-button' }).Count -gt 0)
        if ($hasConfirm) { continue }
        if (@($ids | Where-Object { $_ -like 'react-autowhatever-1-section-*' }).Count -gt 0) { $ov += [pscustomobject]@{ Kind = 'Open Anything palette'; Blocking = $true; NodeId = $c.Id; Detail = 'Ctrl+F palette is open'; Source = 'UIA' }; continue }
        if (@($ids | Where-Object { $_ -like 'checkbox-list-label-*' }).Count -gt 0) { $ov += [pscustomobject]@{ Kind = 'Report export options dialog'; Blocking = $true; NodeId = $c.Id; Detail = 'Select Report Options'; Source = 'UIA' }; continue }
        $texts = @($c.Scope | Where-Object { $_.ControlType -in @('Text', 'TabItem') } | ForEach-Object { [string]$_.Name })
        if ($texts -contains 'GENERAL' -and $texts -contains 'TRANSACTION MESSAGE') { $ov += [pscustomobject]@{ Kind = 'Settings screen (configuration area - DENY)'; Blocking = $true; NodeId = $c.Id; Detail = 'Settings dialog is open'; Source = 'UIA' }; continue }
        $inter = @($c.Scope | Where-Object { (Test-HasPattern $_ 'Invoke') -or $_.ControlType -eq 'Edit' })
        $ov += [pscustomobject]@{ Kind = ('UNKNOWN dialog (' + $c.Kind + ')'); Blocking = $true; NodeId = $c.Id; Detail = ('interactive=' + $inter.Count + '; texts: ' + (Get-TextsIn -Scope $c.Scope) + $(if ($inter.Count -lt 2) { ' - content possibly not exposed to UIA (e.g. POS shortcut dialog)' } else { '' })); Source = 'UIA' }
    }
    if (@($all | Where-Object { $_.ControlType -eq 'Text' -and [string]$_.Name -eq 'SHORTCUTS' -and -not $_.Offscreen }).Count -gt 0) {
        $ov += [pscustomobject]@{ Kind = 'Shortcuts reference panel'; Blocking = $false; NodeId = -1; Detail = 'Shortcuts sheet visible'; Source = 'UIA' }
    }
    return $ov
}

function Find-Modules {
    param($Index, $Containers, $Specs)
    $found = @()
    foreach ($spec in $Specs) {
        $cands = @($Containers | Where-Object { $_.Kind -eq $spec.Container })
        $hit = @()
        foreach ($c in $cands) { if (Test-ModuleSignature -Spec $spec -Index $Index -Scope $c.Scope) { $hit += $c } }
        $where = 'container'
        if ($hit.Count -eq 0 -and $cands.Count -eq 0 -and (Test-ModuleSignature -Spec $spec -Index $Index -Scope $Index.All)) {
            $hit += [pscustomobject]@{ Id = 0; Kind = 'WholeWindow'; Node = $Index.All[0]; Scope = $Index.All }; $where = 'whole window (no container found)'
        }
        foreach ($h in $hit) { $found += [pscustomobject]@{ Spec = $spec; Module = $spec.Module; Container = $h; Where = $where } }
    }
    return $found
}

function Test-ModuleSignature {
    param($Spec, $Index, $Scope)
    $sig = $Spec.Signature
    foreach ($id in @($sig.AllIds)) { if (-not $id) { continue }; if (@($Scope | Where-Object { $_.AutomationId -ceq $id }).Count -eq 0) { return $false } }
    if ($sig.Title) { if (@(Find-ByRule -Rule @{ Type = 'FormTitle'; TitleRegex = $sig.Title } -Index $Index -Scope $Scope).Count -eq 0) { return $false } }
    return $true
}

function Invoke-LocatorV2Analysis {
    param($Nodes, $Visual, $Foreground)
    $index = New-NodeIndex -Nodes $Nodes
    $script:CurrentIndex = $index
    $specs = Get-ModuleSpecs
    $containers = @(Get-UiContainers -Index $index)
    $mods = @(Find-Modules -Index $index -Containers $containers -Specs $specs)
    $modIds = @($mods | ForEach-Object { $_.Container.Id })
    $overlays = @(Get-Overlays -Index $index -Containers $containers -ModuleContainerIds $modIds)
    $blocking = @($overlays | Where-Object { $_.Blocking })

    $activeId = -1; if ($mods.Count) { $activeId = ($mods | ForEach-Object { $_.Container.Id } | Measure-Object -Maximum).Maximum }
    $moduleResults = @(); $allRecords = @(); $rowSumm = @(); $unclassified = @()
    foreach ($m in $mods) {
        $scope = $m.Container.Scope
        $scopeIds = @{}; foreach ($s in $scope) { $scopeIds[[int]$s.Id] = $true }
        $block = $null
        # any blocking overlay rendered after the module container blocks it - including confirm dialogs that
        # Vyapar nests inside the form's own dialog subtree (seen for "Close Sale")
        $above = @($blocking | Where-Object { $_.NodeId -gt $m.Container.Id })
        if ($above.Count -gt 0) { $block = 'Blocked by ' + (($above | ForEach-Object { $_.Kind }) -join ', ') + ' - fields hidden or not reliable.' }
        $recs = @()
        foreach ($f in $m.Spec.Fields) { $recs += Resolve-FieldSpec -Module $m.Module -Spec $f -Index $index -Scope $scope -BlockReason $block }
        $rowNums = @(); $gaps = @()
        if ($m.Spec.Rows) {
            $ri = Get-ModuleRows -Module $m.Module -Columns $m.Spec.Rows -Index $index -Scope $scope -BlockReason $block
            $recs += $ri.Records; $rowSumm += $ri.Rows; $rowNums = $ri.RowNumbers; $gaps = $ri.Gaps
        }
        $unc = @(Get-UnclassifiedActionables -Module $m.Module -Scope $scope -Records $recs)
        $unclassified += $unc
        $problems = @()
        foreach ($r in $recs) {
            if ($r.Status -eq 'AMBIGUOUS') { $problems += ($r.Key + ': AMBIGUOUS (' + $r.MatchCount + ' matches)') }
            if ($r.Status -eq 'MISSING') { $problems += ($r.Key + ': required control MISSING') }
            if ($r.NameCheck -eq 'MISMATCH') { $problems += ($r.Key + ': ID/Name mismatch') }
            if ($r.MissingPatterns) { $problems += ($r.Key + ': expected pattern(s) missing: ' + $r.MissingPatterns) }
        }
        foreach ($rs in @($rowSumm | Where-Object { $_.Module -eq $m.Module })) {
            if ($rs.MissingRequired) { $problems += ('row ' + $rs.Row + ': missing ' + $rs.MissingRequired) }
            if ($rs.Misaligned) { $problems += ('row ' + $rs.Row + ': misaligned ' + $rs.Misaligned) }
        }
        if ($m.Spec.Rows -and $rowNums.Count -eq 0 -and -not $block) { $problems += 'no line-item rows detected' }
        if ($gaps.Count) { $problems += ('row index gaps: ' + ($gaps -join ',')) }
        $verdict = 'READY (read-only verification)'
        if ($block) { $verdict = 'BLOCKED' }
        elseif (@($recs | Where-Object { $_.Status -eq 'AMBIGUOUS' -or $_.NameCheck -eq 'MISMATCH' }).Count) { $verdict = 'STOP' }
        elseif ($problems.Count) { $verdict = 'INCOMPLETE' }
        $title = ''
        $t = @(Find-ByRule -Rule @{ Type = 'FormTitle'; TitleRegex = '.' } -Index $index -Scope $scope); if ($t.Count) { $title = Protect-Text -Text $t[0].Name }
        $moduleResults += [pscustomobject]@{ Module = $m.Module; Active = ($m.Container.Id -eq $activeId); ContainerKind = $m.Container.Kind; ContainerNode = $m.Container.Id
            Where = $m.Where; Title = $title; Evidence = $m.Spec.Evidence; Verdict = $verdict; Problems = $problems; RowNumbers = $rowNums
            Found = @($recs | Where-Object { $_.Status -eq 'FOUND' }).Count; Total = $recs.Count; Unclassified = $unc.Count
            TabOrder = @($m.Spec.TabOrder); TabOrderEvidence = $m.Spec.TabOrderEvidence }
        $allRecords += $recs
    }

    # focus (read) -> which field, and where in the known tab order
    $focus = $null
    $fn = @($index.All | Where-Object { $_.HasKeyboardFocus -eq $true } | Select-Object -Last 1)
    if ($fn.Count) {
        $rec = @($allRecords | Where-Object { $_.NodeId -eq $fn[0].Id } | Select-Object -First 1)
        $k = ''; $pos = ''
        if ($rec.Count) { $k = $rec[0].Module + '.' + $rec[0].Key; $mr = @($moduleResults | Where-Object { $_.Module -eq $rec[0].Module }); if ($mr.Count) { $p = [array]::IndexOf([string[]]$mr[0].TabOrder, $rec[0].Key); if ($p -ge 0) { $pos = 'tab position ' + ($p + 1) + ' of ' + $mr[0].TabOrder.Count } } }
        $focus = [pscustomobject]@{ NodeId = $fn[0].Id; ControlType = $fn[0].ControlType; AutomationId = $fn[0].AutomationId; Field = $k; TabPosition = $pos }
    }

    # duplicate AutomationIds anywhere (benign ones listed)
    $benign = @('titleInLeftNav', 'TXN_TYPE_SALE', 'submitSend', 'submitPrint', 'submitNew', 'generateEinvoice')
    $cnt = @{}; foreach ($n in $index.All) { $i = [string]$n.AutomationId; if ($i -ne '') { if ($cnt.ContainsKey($i)) { $cnt[$i]++ } else { $cnt[$i] = 1 } } }
    $dups = @(); foreach ($k in ($cnt.Keys | Sort-Object)) { if ($cnt[$k] -gt 1) { $dups += [pscustomobject]@{ AutomationId = $k; Count = $cnt[$k]; Class = $(if ($k -match $script:VolatileIdRegex) { 'volatile' } elseif ($benign -contains $k) { 'known-benign' } else { 'UNEXPECTED' }) } } }

    # cross-check UIA with the visual fallback
    $decisions = @()
    $uiaShell = @($overlays | Where-Object { $_.Kind -like 'ConfirmDialog*' }).Count -gt 0
    if ($Visual -and $Visual.Available) {
        if ($Visual.ShellDialogLikely -and -not $uiaShell) { $decisions += 'STOP: visual check sees a Vyapar confirm dialog (red Ok + Cancel) that UI Automation does NOT expose.' }
        elseif ($Visual.ShellDialogLikely) { $decisions += 'OK: confirm dialog seen by both UI Automation and the visual check.' }
        $explained = @($containers | Where-Object { $_.Kind -ne 'SidePanel' }).Count -gt 0 -or @($overlays | Where-Object { $_.Kind -like 'Onboarding*' }).Count -gt 0
        if ($Visual.OverlayLikely -and -not $explained) { $decisions += 'STOP: visual check sees a dimmed modal overlay with no matching dialog in UI Automation.' }
        elseif ($Visual.OverlayLikely) { $decisions += 'OK: dimmed overlay explained by a UIA dialog/coach-mark.' }
    } else {
        $why = 'not run'; if ($Visual) { $why = $Visual.Reason }
        $decisions += ('WARN: visual fallback unavailable (' + $why + ') - a dialog missing from UIA would go undetected.')
    }
    foreach ($o in $blocking) { $decisions += ('STOP: ' + $o.Kind + ' is open (' + $o.Detail + ').') }
    # An empty web document must never be read as "no form open" (seen live while the Windows session was locked).
    $rwa = @($index.All | Where-Object { $_.AutomationId -ceq 'RootWebArea' -or ($_.ControlType -eq 'Document' -and [string]$_.Name -eq 'VyaparApp') })
    $webCount = 0; foreach ($r in $rwa) { $webCount += @(Get-DescendantNodes -Index $index -Id ([int]$r.Id)).Count }
    if (@($Nodes).Count -gt 0 -and ($rwa.Count -eq 0 -or $webCount -lt 20)) {
        $decisions += ('STOP: Vyapar web content is not exposed to UI Automation (page document has ' + $webCount + ' descendants, tree ' + @($Nodes).Count + ' nodes). Possible causes: locked/sleeping Windows session, app still loading, window not rendered. Re-run when Vyapar is visible.')
    }
    foreach ($d in @($dups | Where-Object { $_.Class -eq 'UNEXPECTED' })) { $decisions += ('WARN: AutomationId "' + $d.AutomationId + '" appears ' + $d.Count + ' times.') }

    $state = 'NO-MODULE (no known form open)'
    if ($mods.Count) { $state = 'MODULE: ' + ((@($moduleResults | Sort-Object { -[int]$_.Active }) | ForEach-Object { $_.Module + $(if ($_.Active) { '*' } else { '' }) }) -join ', ') }
    elseif ($blocking.Count) { $state = 'NO-MODULE VISIBLE - a blocking overlay is open (forms behind it are hidden from UIA)' }

    $verdict = 'READY (read-only verification)'
    if (@($decisions | Where-Object { $_ -like 'STOP*' }).Count) { $verdict = 'STOP' }
    elseif (-not $mods.Count) { $verdict = 'NO-MODULE' }
    else {
        $act = @($moduleResults | Where-Object { $_.Active })[0]
        if ($act.Verdict -ne 'READY (read-only verification)') { $verdict = $act.Verdict }
    }
    return [pscustomobject]@{ State = $state; Verdict = $verdict; Modules = $moduleResults; Controls = $allRecords; Rows = $rowSumm
        Unclassified = $unclassified; Overlays = $overlays; Containers = @($containers | ForEach-Object { [pscustomobject]@{ Id = $_.Id; Kind = $_.Kind; Class = (Get-StableClassTokens $_.Node.ClassName); Descendants = $_.Scope.Count } })
        Focus = $focus; DuplicateIds = $dups; Visual = $Visual; Decisions = $decisions; NodeCount = @($Nodes).Count }
}
