# Snapshot.ps1 - READ-ONLY UI Automation tree capture.
#
# Safety design:
#   * Only reads element PROPERTIES (Current.*) and calls GetSupportedPatterns / GetCurrentPattern
#     to read pattern PROPERTIES (e.g. IsReadOnly, ExpandCollapseState, RowCount).
#   * Never calls any action method on any pattern (nothing that clicks, types, selects, expands,
#     scrolls, toggles or moves focus). Test-ReadOnlySafety.ps1 enforces this by scanning the code.
#   * Never reads the text VALUE of any control (ValuePattern.Value is not touched).
#   * Names of list/grid/tree items and numeric-looking text are masked unless -NoRedaction is used.

$script:FieldKeywords = [ordered]@{
    'customer' = 'customer|party|client|buyer|bill\s*to'
    'business' = 'business|company|firm'
    'item'     = 'item|product|particular|description'
    'qty'      = 'qty|quantity'
    'rate'     = 'rate|price|mrp|unit'
    'tax'      = 'tax|gst|igst|cgst|sgst|hsn'
    'discount' = 'discount|disc'
    'payment'  = 'payment|received|paid|balance|cash|mode|bank|due'
    'invoice'  = 'invoice|bill\s*no|inv\s*no|date'
    'total'    = 'total|amount|round'
    'save'     = 'save|submit|done'
    'print'    = 'print|preview'
    'share'    = 'share|whatsapp|email|sms|pdf'
    'cancel'   = 'cancel|close|back|delete'
}

function Get-NodeInfo {
    param(
        $Element,
        [int]$Id,
        [int]$ParentId,
        [int]$Depth,
        [bool]$InData,
        [string]$PrevLabel
    )
    $o = [ordered]@{
        Id                = $Id
        ParentId          = $ParentId
        Depth             = $Depth
        ControlType       = ''
        LocalizedType     = ''
        Name              = ''
        NameLength        = 0
        AutomationId      = ''
        ClassName         = ''
        FrameworkId       = ''
        ProcessId         = $null
        Hwnd              = ''
        Enabled           = $null
        Offscreen         = $null
        Focusable         = $null
        IsPassword        = $null
        HelpText          = ''
        AccessKey         = ''
        AcceleratorKey    = ''
        ItemType          = ''
        X                 = $null
        Y                 = $null
        W                 = $null
        H                 = $null
        Patterns          = ''
        PatternDetail     = ''
        PrevLabel         = $PrevLabel
        InDataContainer   = $InData
        ChildrenSeen      = 0
        ChildrenTruncated = $false
        Error             = ''
    }
    try {
        $cur = $Element.Current
        $type = ($cur.ControlType.ProgrammaticName -replace '^ControlType\.', '')
        $o.ControlType = $type
        $o.LocalizedType = $cur.LocalizedControlType
        $rawName = $cur.Name
        $o.NameLength = 0
        if ($rawName) { $o.NameLength = $rawName.Length }
        $o.Name = Protect-Text -Text $rawName -ControlType $type
        $o.AutomationId = $cur.AutomationId
        $o.ClassName = $cur.ClassName
        $o.FrameworkId = $cur.FrameworkId
        $o.ProcessId = $cur.ProcessId
        if ($cur.NativeWindowHandle -ne 0) { $o.Hwnd = ('0x{0:X}' -f $cur.NativeWindowHandle) }
        $o.Enabled = $cur.IsEnabled
        $o.Offscreen = $cur.IsOffscreen
        $o.Focusable = $cur.IsKeyboardFocusable
        $o.IsPassword = $cur.IsPassword
        $o.HelpText = Protect-Text -Text $cur.HelpText -ControlType $type
        $o.AccessKey = $cur.AccessKey
        $o.AcceleratorKey = $cur.AcceleratorKey
        $o.ItemType = $cur.ItemType
        $r = $cur.BoundingRectangle
        if (-not $r.IsEmpty) {
            $o.X = [int][math]::Round($r.X)
            $o.Y = [int][math]::Round($r.Y)
            $o.W = [int][math]::Round($r.Width)
            $o.H = [int][math]::Round($r.Height)
        }
    } catch {
        $o.Error = $_.Exception.Message
        return [pscustomobject]$o
    }

    $names = @()
    try {
        foreach ($p in @($Element.GetSupportedPatterns())) {
            $names += ($p.ProgrammaticName -replace 'PatternIdentifiers\.Pattern$', '')
        }
    } catch { }
    $o.Patterns = ($names -join ';')

    # Read-only pattern PROPERTIES (never values, never actions)
    $detail = @()
    if ($names -contains 'Value') {
        try {
            $vp = $Element.GetCurrentPattern([System.Windows.Automation.ValuePattern]::Pattern)
            $detail += ('Value.IsReadOnly=' + $vp.Current.IsReadOnly)
        } catch { }
    }
    if ($names -contains 'ExpandCollapse') {
        try {
            $ep = $Element.GetCurrentPattern([System.Windows.Automation.ExpandCollapsePattern]::Pattern)
            $detail += ('ExpandCollapse.State=' + $ep.Current.ExpandCollapseState)
        } catch { }
    }
    if ($names -contains 'Toggle') {
        try {
            $tp = $Element.GetCurrentPattern([System.Windows.Automation.TogglePattern]::Pattern)
            $detail += ('Toggle.State=' + $tp.Current.ToggleState)
        } catch { }
    }
    if ($names -contains 'Grid') {
        try {
            $gp = $Element.GetCurrentPattern([System.Windows.Automation.GridPattern]::Pattern)
            $detail += ('Grid.Rows=' + $gp.Current.RowCount + ',Cols=' + $gp.Current.ColumnCount)
        } catch { }
    }
    if ($names -contains 'Table') {
        try {
            $tbp = $Element.GetCurrentPattern([System.Windows.Automation.TablePattern]::Pattern)
            $detail += ('Table.Rows=' + $tbp.Current.RowCount + ',Cols=' + $tbp.Current.ColumnCount)
        } catch { }
    }
    if ($names -contains 'Selection') {
        try {
            $sp = $Element.GetCurrentPattern([System.Windows.Automation.SelectionPattern]::Pattern)
            $detail += ('Selection.Multi=' + $sp.Current.CanSelectMultiple)
        } catch { }
    }
    if ($names -contains 'Scroll') {
        try {
            $scp = $Element.GetCurrentPattern([System.Windows.Automation.ScrollPattern]::Pattern)
            $detail += ('Scroll.V=' + $scp.Current.VerticallyScrollable + ',H=' + $scp.Current.HorizontallyScrollable)
        } catch { }
    }
    $o.PatternDetail = ($detail -join ';')
    return [pscustomobject]$o
}

function Get-UiaTree {
    param(
        $Root,
        [int]$MaxDepth,
        [int]$MaxNodes,
        [int]$MaxChildren,
        [int]$MaxDataChildren,
        [int]$TimeLimitSeconds,
        [string]$View
    )
    if ($View -eq 'Control') { $walker = [System.Windows.Automation.TreeWalker]::ControlViewWalker }
    elseif ($View -eq 'Content') { $walker = [System.Windows.Automation.TreeWalker]::ContentViewWalker }
    else { $walker = [System.Windows.Automation.TreeWalker]::RawViewWalker }

    $nodes = New-Object System.Collections.Generic.List[object]
    $stack = New-Object System.Collections.Generic.Stack[object]
    $clock = [System.Diagnostics.Stopwatch]::StartNew()
    $nextId = 0
    $stopReason = ''
    $prevText = @{}
    $dataTypes = @('DataGrid', 'Table', 'List', 'Tree')

    $stack.Push(@{ El = $Root; Depth = 0; ParentId = -1; InData = $false })
    while ($stack.Count -gt 0) {
        if ($nodes.Count -ge $MaxNodes) { $stopReason = 'MaxNodes reached'; break }
        if ($clock.Elapsed.TotalSeconds -ge $TimeLimitSeconds) { $stopReason = 'TimeLimit reached'; break }
        $item = $stack.Pop()
        $id = $nextId
        $nextId++

        $prev = ''
        if ($prevText.ContainsKey($item.ParentId)) { $prev = $prevText[$item.ParentId] }
        $info = Get-NodeInfo -Element $item.El -Id $id -ParentId $item.ParentId -Depth $item.Depth -InData $item.InData -PrevLabel $prev
        if ($info.ControlType -eq 'Text' -and $info.NameLength -gt 0) { $prevText[$item.ParentId] = $info.Name }

        $isData = ($dataTypes -contains $info.ControlType) -or ($info.Patterns -match '(^|;)(Grid|Table)(;|$)')
        $childInData = ($item.InData -or $isData)
        $limit = $MaxChildren
        if ($isData -or $item.InData) { $limit = $MaxDataChildren }

        $kids = New-Object System.Collections.Generic.List[object]
        $more = $false
        if ($item.Depth -lt $MaxDepth -and $info.Error -eq '') {
            try {
                $c = $walker.GetFirstChild($item.El)
                while ($null -ne $c) {
                    if ($kids.Count -ge $limit) { $more = $true; break }
                    $kids.Add($c)
                    $c = $walker.GetNextSibling($c)
                }
            } catch { }
        }
        $info.ChildrenSeen = $kids.Count
        $info.ChildrenTruncated = $more
        $nodes.Add($info)

        for ($i = $kids.Count - 1; $i -ge 0; $i--) {
            $stack.Push(@{ El = $kids[$i]; Depth = ($item.Depth + 1); ParentId = $id; InData = $childInData })
        }
    }
    $clock.Stop()
    return [pscustomobject]@{
        Nodes      = $nodes.ToArray()
        StopReason = $stopReason
        Seconds    = [math]::Round($clock.Elapsed.TotalSeconds, 1)
    }
}

function Get-Candidates {
    param(
        $Nodes,
        [string]$Stage
    )
    $out = New-Object System.Collections.Generic.List[object]
    $labels = New-Object System.Collections.Generic.List[object]
    foreach ($n in $Nodes) {
        if ($n.ControlType -eq 'Text' -and $n.NameLength -gt 0 -and $n.NameLength -le 60 -and $null -ne $n.W -and ($n.Name -notlike '<redacted*')) {
            $labels.Add($n)
        }
    }
    foreach ($n in $Nodes) {
        $cats = New-Object System.Collections.Generic.List[string]
        $t = $n.ControlType
        $pat = [string]$n.Patterns
        $hasValue = ($pat -match '(^|;)Value(;|$)')
        $hasExpand = ($pat -match '(^|;)ExpandCollapse(;|$)')
        $readOnly = ([string]$n.PatternDetail -like '*Value.IsReadOnly=True*')

        if ($t -eq 'Edit') {
            if ($readOnly) { $cats.Add('ReadOnlyField') } else { $cats.Add('EditField') }
        }
        elseif ($hasValue -and (-not $readOnly) -and (@('Button', 'ComboBox', 'Text', 'Window', 'Pane', 'Document', 'Image') -notcontains $t)) {
            $cats.Add('EditField(by pattern)')
        }
        if ($t -eq 'ComboBox' -or ($hasExpand -and $hasValue)) { $cats.Add('Dropdown') }
        if ($t -eq 'Button' -or $t -eq 'SplitButton') { $cats.Add('Button') }
        if ($t -eq 'Hyperlink') { $cats.Add('Link') }
        if ($t -eq 'MenuItem' -or $t -eq 'Menu' -or $t -eq 'MenuBar') { $cats.Add('Menu') }
        if ($t -eq 'TabItem') { $cats.Add('Tab') }
        if ($t -eq 'CheckBox' -or $t -eq 'RadioButton') { $cats.Add('Toggle') }
        if (@('DataGrid', 'Table', 'List', 'Tree') -contains $t -or ($pat -match '(^|;)(Grid|Table)(;|$)')) { $cats.Add('TableOrList') }

        $hay = ([string]$n.Name + ' | ' + [string]$n.AutomationId)
        $savePrint = $false
        if ($n.NameLength -le 40 -and ($hay -match '(?i)save|print')) { $savePrint = $true }
        if ($savePrint) { $cats.Add('SaveOrPrintLabel') }

        if ($cats.Count -eq 0) { continue }

        $left = ''
        $above = ''
        $isField = ($cats.Contains('EditField') -or $cats.Contains('ReadOnlyField') -or $cats.Contains('EditField(by pattern)') -or $cats.Contains('Dropdown') -or $cats.Contains('Toggle'))
        if ($isField -and $null -ne $n.W) {
            $cy = $n.Y + ($n.H / 2.0)
            $bestRight = -1
            $bestGap = 100000
            foreach ($l in $labels) {
                $lcy = $l.Y + ($l.H / 2.0)
                $tol = [math]::Max($n.H, $l.H) / 2.0
                $lright = $l.X + $l.W
                if ([math]::Abs($lcy - $cy) -le $tol -and $lright -le ($n.X + 4) -and ($n.X - $lright) -le 400) {
                    if ($lright -gt $bestRight) { $bestRight = $lright; $left = $l.Name }
                }
                $gap = $n.Y - ($l.Y + $l.H)
                if ($gap -ge -4 -and $gap -le 60 -and $l.X -lt ($n.X + $n.W) -and ($l.X + $l.W) -gt $n.X) {
                    if ($gap -lt $bestGap) { $bestGap = $gap; $above = $l.Name }
                }
            }
        }

        $hintHay = ($hay + ' | ' + $left + ' | ' + $above + ' | ' + [string]$n.PrevLabel)
        $hits = @()
        foreach ($k in $script:FieldKeywords.Keys) {
            if ($hintHay -match ('(?i)' + $script:FieldKeywords[$k])) { $hits += $k }
        }

        $out.Add([pscustomobject]@{
            Stage         = $Stage
            Category      = ($cats -join ';')
            ControlType   = $t
            Name          = $n.Name
            AutomationId  = $n.AutomationId
            ClassName     = $n.ClassName
            Patterns      = $n.Patterns
            PatternDetail = $n.PatternDetail
            Enabled       = $n.Enabled
            Offscreen     = $n.Offscreen
            X = $n.X; Y = $n.Y; W = $n.W; H = $n.H
            LeftLabel     = $left
            AboveLabel    = $above
            PrevSiblingText = $n.PrevLabel
            FieldHints    = ($hits -join ';')
            NodeId        = $n.Id
            Depth         = $n.Depth
            ProcessId     = $n.ProcessId
        })
    }
    return $out.ToArray()
}

function Get-TargetUiaWindows {
    param([int[]]$Pids)
    $found = @()
    if (-not $Pids -or $Pids.Count -eq 0) { return $found }
    $root = [System.Windows.Automation.AutomationElement]::RootElement
    $kids = $root.FindAll([System.Windows.Automation.TreeScope]::Children, [System.Windows.Automation.Condition]::TrueCondition)
    foreach ($k in $kids) {
        $pidv = $null
        try { $pidv = $k.Current.ProcessId } catch { continue }
        if ($Pids -contains $pidv) { $found += $k }
    }
    return $found
}

function Save-WindowScreenshot {
    param(
        [int64]$Hwnd,
        [string]$Path
    )
    try {
        Add-Type -AssemblyName System.Drawing
        $rect = [VyNative]::Rect([IntPtr]$Hwnd)
        if (-not $rect) { return $false }
        $w = $rect[2] - $rect[0]
        $h = $rect[3] - $rect[1]
        if ($w -lt 20 -or $h -lt 20) { return $false }
        $bmp = New-Object System.Drawing.Bitmap($w, $h)
        $g = [System.Drawing.Graphics]::FromImage($bmp)
        $g.CopyFromScreen($rect[0], $rect[1], 0, 0, (New-Object System.Drawing.Size($w, $h)))
        $g.Dispose()
        $bmp.Save($Path, [System.Drawing.Imaging.ImageFormat]::Png)
        $bmp.Dispose()
        return $true
    } catch {
        Write-Log ('Screenshot failed: ' + $_.Exception.Message) 'WARN'
        return $false
    }
}

function Invoke-Snapshot {
    param(
        [string]$Stage,
        [string]$NamePattern,
        [int[]]$ProcessIds
    )
    $safe = ConvertTo-SafeName -Text $Stage
    $dir = Join-Path $script:RunFolder (Join-Path 'ui-tree' $safe)
    New-Item -ItemType Directory -Force -Path $dir | Out-Null

    $targets = @(Get-TargetProcesses -NamePattern $NamePattern -ProcessIds $ProcessIds)
    $pids = @($targets | ForEach-Object { [int]$_.ProcessId })
    if ($pids.Count -eq 0) {
        Write-Log ('Stage ' + $Stage + ': no Vyapar process found; nothing captured.') 'WARN'
        return $null
    }

    $windows = @(Get-TargetUiaWindows -Pids $pids)
    Write-Log ('Stage ' + $Stage + ': ' + $windows.Count + ' UIA top-level window(s) for Vyapar processes.')
    $winResults = @()
    $allCandidates = @()
    $idx = 0
    foreach ($w in $windows) {
        $idx++
        $offscreen = $false
        $cls = ''
        $hwnd = 0
        try {
            $offscreen = $w.Current.IsOffscreen
            $cls = $w.Current.ClassName
            $hwnd = $w.Current.NativeWindowHandle
        } catch { }
        if ($offscreen) {
            Write-Log ('  window ' + $idx + ' (' + $cls + ') is offscreen/hidden - skipped.')
            continue
        }
        Write-Log ('  capturing window ' + $idx + ' class=' + $cls + ' ...')
        $tree = Get-UiaTree -Root $w -MaxDepth $script:MaxDepth -MaxNodes $script:MaxNodes -MaxChildren $script:MaxChildren -MaxDataChildren $script:MaxDataChildren -TimeLimitSeconds $script:TimeLimitSeconds -View $script:View
        $count = $tree.Nodes.Count
        if ($count -lt 20 -and $cls -match '^Chrome_WidgetWin') {
            Write-Log '  tree is very small for a Chromium window; waiting 4s and retrying once (Chromium builds its accessibility tree lazily).' 'WARN'
            Start-Sleep -Seconds 4
            $tree = Get-UiaTree -Root $w -MaxDepth $script:MaxDepth -MaxNodes $script:MaxNodes -MaxChildren $script:MaxChildren -MaxDataChildren $script:MaxDataChildren -TimeLimitSeconds $script:TimeLimitSeconds -View $script:View
            $count = $tree.Nodes.Count
        }
        $base = ('w{0}_{1}' -f $idx, (ConvertTo-SafeName -Text $cls))
        Save-Json -Object $tree.Nodes -Path (Join-Path $dir ($base + '.json')) -Depth 4
        $tree.Nodes | Export-Csv -LiteralPath (Join-Path $dir ($base + '.csv')) -NoTypeInformation -Encoding UTF8

        $cands = @(Get-Candidates -Nodes $tree.Nodes -Stage $Stage)
        $allCandidates += $cands

        if ($script:Screenshot -and $hwnd -ne 0) {
            $shot = Join-Path $script:RunFolder ('screenshots\' + $safe + '_' + $base + '.png')
            [void](Save-WindowScreenshot -Hwnd $hwnd -Path $shot)
        }

        $types = @($tree.Nodes | Group-Object ControlType | Sort-Object Count -Descending | Select-Object -First 12 | ForEach-Object { $_.Name + '=' + $_.Count })
        $withId = @($tree.Nodes | Where-Object { $_.AutomationId }).Count
        $withName = @($tree.Nodes | Where-Object { $_.NameLength -gt 0 }).Count
        $fw = @($tree.Nodes | Where-Object { $_.FrameworkId } | Group-Object FrameworkId | ForEach-Object { $_.Name + '=' + $_.Count })
        $winResults += [pscustomobject]@{
            Index            = $idx
            Class            = $cls
            Nodes            = $count
            NodesWithAutomationId = $withId
            NodesWithName    = $withName
            StopReason       = $tree.StopReason
            Seconds          = $tree.Seconds
            TopControlTypes  = ($types -join ', ')
            FrameworkIds     = ($fw -join ', ')
            Candidates       = $cands.Count
        }
        Write-Log ('  captured ' + $count + ' nodes in ' + $tree.Seconds + 's; ' + $cands.Count + ' candidate controls. ' + $tree.StopReason)
    }

    if ($allCandidates.Count -gt 0) {
        $allCandidates | Export-Csv -LiteralPath (Join-Path $dir 'candidates.csv') -NoTypeInformation -Encoding UTF8
    }
    $result = [pscustomobject]@{
        Stage      = $Stage
        When       = (Get-Date -Format 'yyyy-MM-dd HH:mm:ss')
        Windows    = $winResults
        Candidates = $allCandidates
    }
    Save-Json -Object $winResults -Path (Join-Path $dir 'stage-summary.json') -Depth 4
    $script:StageResults.Add($result)
    return $result
}
