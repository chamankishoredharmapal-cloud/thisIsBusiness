# Output.ps1 - writes the locator results into the run folder only.

function Get-PreviousResult {
    param([string]$OutputRoot, [string]$CurrentFolder, [string]$Mode)
    $dirs = @(Get-ChildItem -LiteralPath $OutputRoot -Directory -Filter 'locate-*' -ErrorAction SilentlyContinue | Sort-Object Name)
    for ($i = $dirs.Count - 1; $i -ge 0; $i--) {
        $d = $dirs[$i]
        if ($d.FullName -eq $CurrentFolder) { continue }
        $f = Join-Path $d.FullName 'locator-result.json'
        if (-not (Test-Path -LiteralPath $f)) { continue }
        try {
            $obj = ConvertFrom-Json -InputObject ([System.IO.File]::ReadAllText($f))
            if ($obj.Mode -eq $Mode) { return $obj }
        } catch { }
    }
    return $null
}

function Format-Table-Text {
    param($Rows, [string[]]$Columns, [int[]]$Widths)
    $sb = New-Object System.Text.StringBuilder
    $h = ''
    for ($i = 0; $i -lt $Columns.Count; $i++) { $h += ([string]$Columns[$i]).PadRight($Widths[$i]).Substring(0, $Widths[$i]) + ' ' }
    [void]$sb.AppendLine($h.TrimEnd())
    [void]$sb.AppendLine(('-' * ($h.Length)))
    foreach ($r in $Rows) {
        $l = ''
        for ($i = 0; $i -lt $Columns.Count; $i++) {
            $v = [string]$r.($Columns[$i])
            if ($v.Length -gt $Widths[$i]) { $v = $v.Substring(0, $Widths[$i] - 1) + '~' }
            $l += $v.PadRight($Widths[$i]) + ' '
        }
        [void]$sb.AppendLine($l.TrimEnd())
    }
    return $sb.ToString()
}

function Write-LocatorSummary {
    param($Result, [string]$Path)
    $a = $Result.Analysis
    $sb = New-Object System.Text.StringBuilder
    [void]$sb.AppendLine('VyaparFieldLocator ' + $Result.ToolVersion + ' - READ-ONLY field report')
    [void]$sb.AppendLine('==============================================================')
    [void]$sb.AppendLine('Started       : ' + $Result.Started)
    [void]$sb.AppendLine('Mode          : ' + $Result.Mode + $(if ($Result.Source) { '  (' + $Result.Source + ')' } else { '' }))
    if ($Result.Target) {
        [void]$sb.AppendLine('Vyapar        : ' + $Result.Target.ExecutablePath + '  v' + $Result.Target.ProductVersion)
        [void]$sb.AppendLine('Vyapar PIDs   : ' + ($Result.Target.VyaparPids -join ', ') + '   main=' + $Result.Target.MainPid)
        [void]$sb.AppendLine('Window status : ' + $Result.Target.WindowStatus + '  ' + $Result.Target.WindowMessage)
        [void]$sb.AppendLine('Excluded procs: ' + @($Result.Target.ExcludedProcesses).Count + ' (automation-flagged: ' + @($Result.Target.ExcludedProcesses | Where-Object { $_.AutomationFlagged }).Count + ')')
    }
    if ($Result.Capture) { [void]$sb.AppendLine('Capture       : ' + $Result.Capture.Nodes + ' nodes in ' + $Result.Capture.Seconds + 's ' + $Result.Capture.StopReason + $(if ($Result.Capture.Retried) { ' (retried once)' } else { '' })) }
    if (-not $a) {
        [void]$sb.AppendLine('')
        [void]$sb.AppendLine('No analysis: ' + $Result.Verdict)
        Write-Utf8File -Path $Path -Text $sb.ToString()
        return
    }
    [void]$sb.AppendLine('Form state    : ' + $a.FormState + '   tab=' + $a.FormTab + '   dialogs=' + $a.DialogCount)
    [void]$sb.AppendLine('Search scope  : ' + $a.Scope)
    [void]$sb.AppendLine('Focused       : ' + $(if ($a.FocusedElement) { $a.FocusedElement } else { '(none reported)' }))
    [void]$sb.AppendLine('Open popups   : ' + @($a.Popups).Count)
    foreach ($p in $a.Popups) { [void]$sb.AppendLine('   - ' + $p.Kind + ' (' + $p.ItemCount + ' items) ' + $p.Items) }
    [void]$sb.AppendLine('Line rows     : ' + (@($a.RowIndices) -join ', ') + $(if (@($a.RowGaps).Count) { '   GAPS: ' + (@($a.RowGaps) -join ',') } else { '' }))
    [void]$sb.AppendLine('VERDICT       : ' + $Result.Verdict)
    [void]$sb.AppendLine('')
    [void]$sb.AppendLine('CONTROLS')
    $cols = @('Key', 'Status', 'ControlType', 'AutomationId', 'IdReliability', 'UsefulPatterns', 'Name', 'ValueState', 'DisplayText')
    $w = @(18, 11, 10, 26, 22, 40, 34, 16, 18)
    [void]$sb.AppendLine((Format-Table-Text -Rows $a.Controls -Columns $cols -Widths $w))
    [void]$sb.AppendLine('LINE ITEM COLUMNS')
    [void]$sb.AppendLine((Format-Table-Text -Rows $a.RowControls -Columns $cols -Widths $w))
    if (@($a.Rows).Count) {
        [void]$sb.AppendLine((Format-Table-Text -Rows $a.Rows -Columns @('Row', 'ColumnsFound', 'ColumnsExpected', 'MissingRequired', 'Misaligned', 'Offscreen') -Widths @(5, 13, 16, 30, 30, 10)))
    }
    [void]$sb.AppendLine('DUPLICATE AUTOMATION IDS IN TREE')
    foreach ($d in $a.DuplicateIds) { [void]$sb.AppendLine('   ' + $d.AutomationId + '  x' + $d.Count + '  [' + $d.ControlTypes + ']' + $(if ($d.Volatile) { '  volatile' } else { '' })) }
    [void]$sb.AppendLine('')
    [void]$sb.AppendLine('CHANGES SINCE PREVIOUS ' + $Result.Mode.ToUpper() + ' RUN' + $(if ($Result.PreviousRun) { ' (' + $Result.PreviousRun + ')' } else { ' (none found)' }))
    foreach ($c in $Result.IdDrift) { [void]$sb.AppendLine('   ' + $c.Key + ': ' + $c.Change + '  ' + $c.Before + ' -> ' + $c.After) }
    [void]$sb.AppendLine('')
    [void]$sb.AppendLine('PROBLEMS')
    if (@($a.Problems).Count -eq 0) { [void]$sb.AppendLine('   none') }
    foreach ($p in $a.Problems) { [void]$sb.AppendLine('   - ' + $p) }
    [void]$sb.AppendLine('')
    [void]$sb.AppendLine('NOTES')
    foreach ($c in (@($a.Controls) + @($a.RowControls))) { if ($c.Notes) { [void]$sb.AppendLine('   ' + $c.Key + ': ' + $c.Notes) } }
    [void]$sb.AppendLine('')
    [void]$sb.AppendLine('Values are masked unless -RevealValues was used. Nothing in Vyapar was clicked, typed, focused or changed.')
    Write-Utf8File -Path $Path -Text $sb.ToString()
}

function Save-LocatorOutputs {
    param($Result, $Nodes, [string]$RunFolder)
    Save-Json -Object $Result -Path (Join-Path $RunFolder 'locator-result.json') -Depth 8
    if ($Result.Analysis) {
        $all = @($Result.Analysis.Controls) + @($Result.Analysis.RowControls)
        $all | Export-Csv -LiteralPath (Join-Path $RunFolder 'controls.csv') -NoTypeInformation -Encoding UTF8
    }
    Write-LocatorSummary -Result $Result -Path (Join-Path $RunFolder 'summary.txt')
    if ($Nodes) {
        # privacy-filtered tree for debugging: names masked unless known labels, values never written
        $safe = @()
        foreach ($n in $Nodes) {
            $safe += [pscustomobject]@{
                Id = $n.Id; ParentId = $n.ParentId; Depth = $n.Depth; ControlType = $n.ControlType
                Name = (Protect-Text -Text $n.Name); NameLength = $n.NameLength; AutomationId = $n.AutomationId
                ClassName = $n.ClassName; FrameworkId = $n.FrameworkId; ProcessId = $n.ProcessId
                Enabled = $n.Enabled; Offscreen = $n.Offscreen; X = $n.X; Y = $n.Y; W = $n.W; H = $n.H
                Patterns = $n.Patterns; PatternDetail = $n.PatternDetail; ValueState = $(if (Test-HasPattern $n 'Value') { Get-ValueState -Node $n } else { '' })
            }
        }
        Save-Json -Object $safe -Path (Join-Path $RunFolder 'tree-masked.json') -Depth 4
    }
}
