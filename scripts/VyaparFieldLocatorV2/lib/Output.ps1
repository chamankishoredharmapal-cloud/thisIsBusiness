# Output.ps1 - writes results into the run folder only.

function Format-TextTable {
    param($Rows, [string[]]$Columns, [int[]]$Widths)
    $sb = New-Object System.Text.StringBuilder
    $h = ''; for ($i = 0; $i -lt $Columns.Count; $i++) { $h += ([string]$Columns[$i]).PadRight($Widths[$i]).Substring(0, $Widths[$i]) + ' ' }
    [void]$sb.AppendLine($h.TrimEnd()); [void]$sb.AppendLine(('-' * $h.Length))
    foreach ($r in $Rows) {
        $l = ''
        for ($i = 0; $i -lt $Columns.Count; $i++) { $v = [string]$r.($Columns[$i]); if ($v.Length -gt $Widths[$i]) { $v = $v.Substring(0, $Widths[$i] - 1) + '~' }; $l += $v.PadRight($Widths[$i]) + ' ' }
        [void]$sb.AppendLine($l.TrimEnd())
    }
    return $sb.ToString()
}

function Write-V2Summary {
    param($Result, [string]$Path)
    $a = $Result.Analysis
    $sb = New-Object System.Text.StringBuilder
    [void]$sb.AppendLine($Result.Tool + ' ' + $Result.ToolVersion + ' - READ-ONLY locator report')
    [void]$sb.AppendLine('====================================================================')
    [void]$sb.AppendLine('Started   : ' + $Result.Started + '   Mode: ' + $Result.Mode + $(if ($Result.Source) { ' (' + $Result.Source + ')' } else { '' }))
    if ($Result.Target) {
        [void]$sb.AppendLine('Vyapar    : ' + $Result.Target.ExecutablePath + ' v' + $Result.Target.ProductVersion + '  pids=' + ($Result.Target.VyaparPids -join ',') + ' main=' + $Result.Target.MainPid)
        [void]$sb.AppendLine('Window    : ' + $Result.Target.WindowStatus + ' ' + $Result.Target.WindowMessage)
        [void]$sb.AppendLine('Foreground: Vyapar has focus = ' + $Result.Target.Foreground.VyaparHasFocus + ' (' + $Result.Target.Foreground.Detail + ')')
        [void]$sb.AppendLine('Excluded  : ' + @($Result.Target.ExcludedProcesses).Count + ' helper process(es), automation-flagged=' + @($Result.Target.ExcludedProcesses | Where-Object { $_.AutomationFlagged }).Count)
        foreach ($w in $Result.Target.Windows) { [void]$sb.AppendLine('   window pid=' + $w.Pid + ' class=' + $w.ClassName + ' rect=' + $w.X + ',' + $w.Y + ' ' + $w.W + 'x' + $w.H + '  => ' + $w.Role) }
    }
    if ($Result.Capture) { [void]$sb.AppendLine('Capture   : ' + $Result.Capture.Nodes + ' nodes ' + $Result.Capture.Seconds + 's ' + $Result.Capture.StopReason) }
    if (-not $a) { [void]$sb.AppendLine(''); [void]$sb.AppendLine('VERDICT: ' + $Result.Verdict); Write-Utf8File -Path $Path -Text $sb.ToString(); return }
    [void]$sb.AppendLine('State     : ' + $a.State)
    [void]$sb.AppendLine('VERDICT   : ' + $a.Verdict)
    [void]$sb.AppendLine('')
    [void]$sb.AppendLine('DECISIONS (UIA + visual cross-check)')
    foreach ($d in $a.Decisions) { [void]$sb.AppendLine('   ' + $d) }
    if (@($a.Decisions).Count -eq 0) { [void]$sb.AppendLine('   none') }
    [void]$sb.AppendLine('')
    [void]$sb.AppendLine('VISUAL     : ' + $(if ($a.Visual -and $a.Visual.Available) { 'dim=' + $a.Visual.DimFraction + ' overlay=' + $a.Visual.OverlayLikely + ' shellDialog=' + $a.Visual.ShellDialogLikely + ' (' + $a.Visual.Source + ')' } else { 'unavailable' }))
    [void]$sb.AppendLine('CONTAINERS : ' + ((@($a.Containers) | ForEach-Object { $_.Kind + '#' + $_.Id }) -join ', '))
    [void]$sb.AppendLine('OVERLAYS')
    foreach ($o in $a.Overlays) { [void]$sb.AppendLine('   [' + $(if ($o.Blocking) { 'BLOCKING' } else { 'info' }) + '] ' + $o.Kind + ' - ' + $o.Detail) }
    if (@($a.Overlays).Count -eq 0) { [void]$sb.AppendLine('   none') }
    [void]$sb.AppendLine('FOCUS      : ' + $(if ($a.Focus) { $a.Focus.ControlType + ' id=' + $a.Focus.AutomationId + ' field=' + $a.Focus.Field + ' ' + $a.Focus.TabPosition } else { '(none in tree)' }))
    [void]$sb.AppendLine('')
    foreach ($m in $a.Modules) {
        [void]$sb.AppendLine('MODULE ' + $m.Module + $(if ($m.Active) { '  [ACTIVE]' } else { '  [background]' }) + '  container=' + $m.ContainerKind + '#' + $m.ContainerNode + '  title=' + $m.Title + '  verdict=' + $m.Verdict)
        [void]$sb.AppendLine('   evidence: ' + $m.Evidence + ' | found ' + $m.Found + '/' + $m.Total + ' | unclassified actionables: ' + $m.Unclassified + ' | tab order: ' + $m.TabOrderEvidence)
        foreach ($p in $m.Problems) { [void]$sb.AppendLine('   PROBLEM: ' + $p) }
        $rows = @($a.Controls | Where-Object { $_.Module -eq $m.Module })
        [void]$sb.AppendLine((Format-TextTable -Rows $rows -Columns @('Key', 'Status', 'Safety', 'ControlType', 'AutomationId', 'IdReliability', 'Patterns', 'Name', 'ValueState', 'DisplayText') -Widths @(22, 11, 10, 10, 30, 15, 34, 28, 15, 18)))
    }
    if (@($a.Unclassified).Count) {
        [void]$sb.AppendLine('UNCLASSIFIED ACTIONABLE CONTROLS (all DENY)')
        [void]$sb.AppendLine((Format-TextTable -Rows $a.Unclassified -Columns @('Module', 'ControlType', 'AutomationId', 'Name', 'Patterns') -Widths @(16, 10, 30, 30, 30)))
    }
    [void]$sb.AppendLine('DUPLICATE AUTOMATION IDS')
    foreach ($d in $a.DuplicateIds) { [void]$sb.AppendLine('   ' + $d.AutomationId + ' x' + $d.Count + ' (' + $d.Class + ')') }
    [void]$sb.AppendLine('')
    [void]$sb.AppendLine('Values and names are masked unless -RevealValues. Nothing in Vyapar was clicked, typed, focused or changed.')
    Write-Utf8File -Path $Path -Text $sb.ToString()
}

function Save-V2Outputs {
    param($Result, $Nodes, [string]$RunFolder)
    Save-Json -Object $Result -Path (Join-Path $RunFolder 'result.json') -Depth 7
    if ($Result.Analysis) {
        @($Result.Analysis.Controls) | Export-Csv -LiteralPath (Join-Path $RunFolder 'controls.csv') -NoTypeInformation -Encoding UTF8
        if (@($Result.Analysis.Unclassified).Count) { @($Result.Analysis.Unclassified) | Export-Csv -LiteralPath (Join-Path $RunFolder 'unclassified.csv') -NoTypeInformation -Encoding UTF8 }
    }
    Write-V2Summary -Result $Result -Path (Join-Path $RunFolder 'summary.txt')
    if ($Nodes) {
        $safe = @()
        foreach ($n in $Nodes) {
            $safe += [pscustomobject]@{ Id = $n.Id; ParentId = $n.ParentId; Depth = $n.Depth; ControlType = $n.ControlType; Name = (Protect-Text -Text $n.Name)
                HelpText = (Protect-Text -Text $n.HelpText); AutomationId = $n.AutomationId; ClassName = $n.ClassName; Enabled = $n.Enabled; Offscreen = $n.Offscreen
                HasKeyboardFocus = $n.HasKeyboardFocus; X = $n.X; Y = $n.Y; W = $n.W; H = $n.H; Patterns = $n.Patterns; PatternDetail = $n.PatternDetail
                ValueState = $(if (Test-HasPattern $n 'Value') { Get-ValueState -Node $n } else { '' }) }
        }
        Save-Json -Object $safe -Path (Join-Path $RunFolder 'tree-masked.json') -Depth 3
    }
}
