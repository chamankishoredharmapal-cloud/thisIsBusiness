# Capture.ps1 - read-only UIA snapshot + importers for saved trees (VyaparExplorer and full-audit formats).
# Reads element properties and pattern PROPERTIES only (IsReadOnly, Value text, ExpandCollapse/Toggle state,
# Grid row/column counts, Selection.CanSelectMultiple). No pattern action is ever called.

function Get-NodeRecord {
    param($Element, [int]$Id, [int]$ParentId, [int]$Depth)
    $o = [ordered]@{ Id = $Id; ParentId = $ParentId; Depth = $Depth; ControlType = ''; Name = ''; HelpText = ''; AutomationId = ''
        ClassName = ''; FrameworkId = ''; ProcessId = $null; Enabled = $null; Offscreen = $null; HasKeyboardFocus = $null; IsPassword = $null
        X = $null; Y = $null; W = $null; H = $null; Patterns = ''; PatternDetail = ''; ValueText = $null; ValueReadError = $false; Error = '' }
    try {
        $cur = $Element.Current
        $o.ControlType = ($cur.ControlType.ProgrammaticName -replace '^ControlType\.', '')
        $o.Name = [string]$cur.Name; $o.HelpText = [string]$cur.HelpText
        $o.AutomationId = [string]$cur.AutomationId; $o.ClassName = [string]$cur.ClassName; $o.FrameworkId = [string]$cur.FrameworkId
        $o.ProcessId = $cur.ProcessId; $o.Enabled = $cur.IsEnabled; $o.Offscreen = $cur.IsOffscreen
        $o.HasKeyboardFocus = $cur.HasKeyboardFocus; $o.IsPassword = $cur.IsPassword
        $r = $cur.BoundingRectangle
        if (-not $r.IsEmpty) { $o.X = [int][math]::Round($r.X); $o.Y = [int][math]::Round($r.Y); $o.W = [int][math]::Round($r.Width); $o.H = [int][math]::Round($r.Height) }
    } catch { $o.Error = $_.Exception.Message; return [pscustomobject]$o }
    $names = @()
    try { foreach ($p in @($Element.GetSupportedPatterns())) { $names += ($p.ProgrammaticName -replace 'PatternIdentifiers\.Pattern$', '') } } catch { }
    $o.Patterns = ($names -join ';')
    $d = @()
    if ($names -contains 'Value') {
        try {
            $vp = $Element.GetCurrentPattern([System.Windows.Automation.ValuePattern]::Pattern)
            $d += ('Value.IsReadOnly=' + $vp.Current.IsReadOnly)
            if (-not $o.IsPassword -and $o.ControlType -ne 'Document') { $o.ValueText = [string]$vp.Current.Value }
        } catch { $o.ValueReadError = $true }
    }
    if ($names -contains 'ExpandCollapse') { try { $d += ('ExpandCollapse.State=' + $Element.GetCurrentPattern([System.Windows.Automation.ExpandCollapsePattern]::Pattern).Current.ExpandCollapseState) } catch { } }
    if ($names -contains 'Toggle') { try { $d += ('Toggle.State=' + $Element.GetCurrentPattern([System.Windows.Automation.TogglePattern]::Pattern).Current.ToggleState) } catch { } }
    if ($names -contains 'Grid') { try { $g = $Element.GetCurrentPattern([System.Windows.Automation.GridPattern]::Pattern); $d += ('Grid.Rows=' + $g.Current.RowCount + ',Cols=' + $g.Current.ColumnCount) } catch { } }
    if ($names -contains 'Selection') { try { $d += ('Selection.Multi=' + $Element.GetCurrentPattern([System.Windows.Automation.SelectionPattern]::Pattern).Current.CanSelectMultiple) } catch { } }
    $o.PatternDetail = ($d -join ';')
    return [pscustomobject]$o
}

function Get-LiveNodes {
    param($Root, [int]$MaxDepth = 70, [int]$MaxNodes = 8000, [int]$TimeLimitSeconds = 90)
    $walker = [System.Windows.Automation.TreeWalker]::RawViewWalker
    $nodes = New-Object System.Collections.Generic.List[object]
    $stack = New-Object System.Collections.Generic.Stack[object]
    $clock = [System.Diagnostics.Stopwatch]::StartNew()
    $nextId = 0; $stop = ''
    $stack.Push(@{ El = $Root; Depth = 0; ParentId = -1 })
    while ($stack.Count -gt 0) {
        if ($nodes.Count -ge $MaxNodes) { $stop = 'MaxNodes reached'; break }
        if ($clock.Elapsed.TotalSeconds -ge $TimeLimitSeconds) { $stop = 'TimeLimit reached'; break }
        $item = $stack.Pop(); $id = $nextId; $nextId++
        $rec = Get-NodeRecord -Element $item.El -Id $id -ParentId $item.ParentId -Depth $item.Depth
        $nodes.Add($rec)
        if ($item.Depth -ge $MaxDepth -or $rec.Error -ne '') { continue }
        $kids = New-Object System.Collections.Generic.List[object]
        try { $c = $walker.GetFirstChild($item.El); while ($null -ne $c) { $kids.Add($c); $c = $walker.GetNextSibling($c) } } catch { }
        for ($i = $kids.Count - 1; $i -ge 0; $i--) { $stack.Push(@{ El = $kids[$i]; Depth = ($item.Depth + 1); ParentId = $id }) }
    }
    $clock.Stop()
    return [pscustomobject]@{ Nodes = $nodes.ToArray(); StopReason = $stop; Seconds = [math]::Round($clock.Elapsed.TotalSeconds, 1) }
}

# Loads a saved tree. Accepts VyaparExplorer w*.json and full-audit tree-masked.json; normalises field names.
function Import-SavedTree {
    param([string]$Path)
    # PS 5.1: ConvertFrom-Json emits a JSON array as ONE object; do not wrap it in @() (that nests it).
    $data = ConvertFrom-Json -InputObject ([System.IO.File]::ReadAllText($Path))
    $out = New-Object System.Collections.Generic.List[object]
    foreach ($n in $data) {
        $focus = $null
        if ($n.PSObject.Properties['HasKeyboardFocus']) { $focus = $n.HasKeyboardFocus } elseif ($n.PSObject.Properties['HasFocus']) { $focus = $n.HasFocus }
        $help = ''; if ($n.PSObject.Properties['HelpText']) { $help = [string]$n.HelpText }
        $out.Add([pscustomobject]@{ Id = [int]$n.Id; ParentId = [int]$n.ParentId; Depth = [int]$n.Depth; ControlType = [string]$n.ControlType
            Name = [string]$n.Name; HelpText = $help; AutomationId = [string]$n.AutomationId; ClassName = [string]$n.ClassName
            Enabled = $n.Enabled; Offscreen = $n.Offscreen; HasKeyboardFocus = $focus
            X = $n.X; Y = $n.Y; W = $n.W; H = $n.H; Patterns = [string]$n.Patterns; PatternDetail = [string]$n.PatternDetail })
    }
    return $out.ToArray()
}
