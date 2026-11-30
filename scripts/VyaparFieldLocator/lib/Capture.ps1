# Capture.ps1 - read-only snapshot of the Vyapar UI Automation tree.
# Reads element properties (Current.*) and pattern PROPERTIES only:
#   Value.IsReadOnly, Value text, ExpandCollapse state, Toggle state, Grid/Table row+column counts,
#   Selection.CanSelectMultiple. No pattern action method is ever called.
# The resulting node records use the same field names as VyaparExplorer's ui-tree JSON, so the
# locator engine can also analyse explorer output offline.

function Get-NodeRecord {
    param($Element, [int]$Id, [int]$ParentId, [int]$Depth)
    $o = [ordered]@{
        Id = $Id; ParentId = $ParentId; Depth = $Depth
        ControlType = ''; Name = ''; NameLength = 0; AutomationId = ''; ClassName = ''; FrameworkId = ''
        ProcessId = $null; Enabled = $null; Offscreen = $null; Focusable = $null; HasKeyboardFocus = $null; IsPassword = $null
        X = $null; Y = $null; W = $null; H = $null
        Patterns = ''; PatternDetail = ''; ValueText = $null; ValueReadError = $false; Error = ''
    }
    try {
        $cur = $Element.Current
        $o.ControlType = ($cur.ControlType.ProgrammaticName -replace '^ControlType\.', '')
        $o.Name = [string]$cur.Name
        $o.NameLength = $o.Name.Length
        $o.AutomationId = [string]$cur.AutomationId
        $o.ClassName = [string]$cur.ClassName
        $o.FrameworkId = [string]$cur.FrameworkId
        $o.ProcessId = $cur.ProcessId
        $o.Enabled = $cur.IsEnabled
        $o.Offscreen = $cur.IsOffscreen
        $o.Focusable = $cur.IsKeyboardFocusable
        $o.HasKeyboardFocus = $cur.HasKeyboardFocus
        $o.IsPassword = $cur.IsPassword
        $r = $cur.BoundingRectangle
        if (-not $r.IsEmpty) {
            $o.X = [int][math]::Round($r.X); $o.Y = [int][math]::Round($r.Y)
            $o.W = [int][math]::Round($r.Width); $o.H = [int][math]::Round($r.Height)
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

    $detail = @()
    if ($names -contains 'Value') {
        try {
            $vp = $Element.GetCurrentPattern([System.Windows.Automation.ValuePattern]::Pattern)
            $detail += ('Value.IsReadOnly=' + $vp.Current.IsReadOnly)
            if (-not $o.IsPassword -and $o.ControlType -ne 'Document') { $o.ValueText = [string]$vp.Current.Value }
        } catch { $o.ValueReadError = $true }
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
    if ($names -contains 'Selection') {
        try {
            $sp = $Element.GetCurrentPattern([System.Windows.Automation.SelectionPattern]::Pattern)
            $detail += ('Selection.Multi=' + $sp.Current.CanSelectMultiple)
        } catch { }
    }
    $o.PatternDetail = ($detail -join ';')
    return [pscustomobject]$o
}

function Get-LiveNodes {
    param($Root, [int]$MaxDepth = 60, [int]$MaxNodes = 6000, [int]$TimeLimitSeconds = 60)
    $walker = [System.Windows.Automation.TreeWalker]::RawViewWalker
    $nodes = New-Object System.Collections.Generic.List[object]
    $stack = New-Object System.Collections.Generic.Stack[object]
    $clock = [System.Diagnostics.Stopwatch]::StartNew()
    $nextId = 0
    $stop = ''
    $stack.Push(@{ El = $Root; Depth = 0; ParentId = -1 })
    while ($stack.Count -gt 0) {
        if ($nodes.Count -ge $MaxNodes) { $stop = 'MaxNodes reached'; break }
        if ($clock.Elapsed.TotalSeconds -ge $TimeLimitSeconds) { $stop = 'TimeLimit reached'; break }
        $item = $stack.Pop()
        $id = $nextId; $nextId++
        $rec = Get-NodeRecord -Element $item.El -Id $id -ParentId $item.ParentId -Depth $item.Depth
        $nodes.Add($rec)
        if ($item.Depth -ge $MaxDepth -or $rec.Error -ne '') { continue }
        $kids = New-Object System.Collections.Generic.List[object]
        try {
            $c = $walker.GetFirstChild($item.El)
            while ($null -ne $c) { $kids.Add($c); $c = $walker.GetNextSibling($c) }
        } catch { }
        for ($i = $kids.Count - 1; $i -ge 0; $i--) {
            $stack.Push(@{ El = $kids[$i]; Depth = ($item.Depth + 1); ParentId = $id })
        }
    }
    $clock.Stop()
    return [pscustomobject]@{ Nodes = $nodes.ToArray(); StopReason = $stop; Seconds = [math]::Round($clock.Elapsed.TotalSeconds, 1) }
}

function Import-ExplorerNodes {
    param([string]$Path)
    $raw = [System.IO.File]::ReadAllText($Path)
    $data = ConvertFrom-Json -InputObject $raw
    return @($data)
}
