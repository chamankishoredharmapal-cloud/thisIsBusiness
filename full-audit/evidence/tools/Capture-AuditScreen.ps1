# Capture-AuditScreen.ps1 - READ-ONLY UI Automation snapshot of the current Vyapar screen for the full audit.
# Reuses VyaparFieldLocator's process/window discovery (excludes the hidden automation-flagged Chromium).
# Reads element properties and pattern PROPERTIES only. No input, no focus change, no pattern actions.
#
# Writes (under full-audit\ui-trees\<Name>\):
#   tree-masked.json   every node; names masked when they may be business data
#   interactive.csv    buttons / menu items / edits / combos / checkboxes / tabs / links / list items
#   labels.txt         unique visible texts (masked)
#   shortcuts.txt      names / tooltips that mention keys (Ctrl, Alt, Shift, Esc, Enter, F1-F12, Tab)
# Optionally writes an UNMASKED copy to -RawDir (use a temporary folder outside the project; delete after use).

param(
    [Parameter(Mandatory = $true)][string]$Name,
    [string]$OutRoot = (Join-Path (Split-Path -Parent (Split-Path -Parent $PSScriptRoot)) 'ui-trees'),
    [string]$RawDir,
    [string]$SensitiveListFile,
    [int]$MaxNodes = 8000
)
$ErrorActionPreference = 'Stop'
$locLib = 'E:\vyaparDOC\scripts\VyaparFieldLocator\lib'
foreach ($lib in @('Common.ps1', 'FieldRules.ps1', 'Target.ps1')) { . (Join-Path $locLib $lib) }
$script:RevealValues = $false

$shortcutRegex = '(?i)\b(ctrl|alt|shift|esc|enter|tab)\b\s*\+?|\bF([1-9]|1[0-2])\b'
$sensitive = @()
if ($SensitiveListFile -and (Test-Path -LiteralPath $SensitiveListFile)) {
    $sensitive = @(Get-Content -LiteralPath $SensitiveListFile | Where-Object { $_.Trim().Length -ge 3 } | ForEach-Object { $_.Trim() })
}

function Get-AuditNode {
    param($Element, [int]$Id, [int]$ParentId, [int]$Depth)
    $o = [ordered]@{ Id = $Id; ParentId = $ParentId; Depth = $Depth; ControlType = ''; Name = ''; HelpText = ''; AccessKey = ''
        AcceleratorKey = ''; AutomationId = ''; ClassName = ''; Enabled = $null; Offscreen = $null; HasFocus = $null
        X = $null; Y = $null; W = $null; H = $null; Patterns = ''; PatternDetail = ''; Error = '' }
    try {
        $c = $Element.Current
        $o.ControlType = ($c.ControlType.ProgrammaticName -replace '^ControlType\.', '')
        $o.Name = [string]$c.Name; $o.HelpText = [string]$c.HelpText
        $o.AccessKey = [string]$c.AccessKey; $o.AcceleratorKey = [string]$c.AcceleratorKey
        $o.AutomationId = [string]$c.AutomationId; $o.ClassName = [string]$c.ClassName
        $o.Enabled = $c.IsEnabled; $o.Offscreen = $c.IsOffscreen; $o.HasFocus = $c.HasKeyboardFocus
        $r = $c.BoundingRectangle
        if (-not $r.IsEmpty) { $o.X = [int]$r.X; $o.Y = [int]$r.Y; $o.W = [int]$r.Width; $o.H = [int]$r.Height }
    } catch { $o.Error = $_.Exception.Message; return [pscustomobject]$o }
    $names = @()
    try { foreach ($p in @($Element.GetSupportedPatterns())) { $names += ($p.ProgrammaticName -replace 'PatternIdentifiers\.Pattern$', '') } } catch { }
    $o.Patterns = ($names -join ';')
    $d = @()
    if ($names -contains 'Value') { try { $d += ('Value.IsReadOnly=' + $Element.GetCurrentPattern([System.Windows.Automation.ValuePattern]::Pattern).Current.IsReadOnly) } catch { } }
    if ($names -contains 'ExpandCollapse') { try { $d += ('ExpandCollapse.State=' + $Element.GetCurrentPattern([System.Windows.Automation.ExpandCollapsePattern]::Pattern).Current.ExpandCollapseState) } catch { } }
    if ($names -contains 'Toggle') { try { $d += ('Toggle.State=' + $Element.GetCurrentPattern([System.Windows.Automation.TogglePattern]::Pattern).Current.ToggleState) } catch { } }
    if ($names -contains 'Grid') { try { $g = $Element.GetCurrentPattern([System.Windows.Automation.GridPattern]::Pattern); $d += ('Grid.Rows=' + $g.Current.RowCount + ',Cols=' + $g.Current.ColumnCount) } catch { } }
    $o.PatternDetail = ($d -join ';')
    return [pscustomobject]$o
}

Add-Type -AssemblyName UIAutomationClient
Add-Type -AssemblyName UIAutomationTypes
$proc = Get-VyaparProcessInfo
$win = Get-VyaparTargetWindow -ProcInfo $proc
if ($win.Status -ne 'OK') { Write-Host ('NO TARGET: ' + $win.Status + ' ' + $win.Message); exit 2 }

$walker = [System.Windows.Automation.TreeWalker]::RawViewWalker
$nodes = New-Object System.Collections.Generic.List[object]
$stack = New-Object System.Collections.Generic.Stack[object]
$stack.Push(@{ El = $win.Element; Depth = 0; ParentId = -1 })
$clock = [System.Diagnostics.Stopwatch]::StartNew()
$next = 0
while ($stack.Count -gt 0 -and $nodes.Count -lt $MaxNodes -and $clock.Elapsed.TotalSeconds -lt 90) {
    $it = $stack.Pop(); $id = $next; $next++
    $rec = Get-AuditNode -Element $it.El -Id $id -ParentId $it.ParentId -Depth $it.Depth
    $nodes.Add($rec)
    if ($rec.Error -ne '' -or $it.Depth -ge 70) { continue }
    $kids = New-Object System.Collections.Generic.List[object]
    try { $c = $walker.GetFirstChild($it.El); while ($null -ne $c) { $kids.Add($c); $c = $walker.GetNextSibling($c) } } catch { }
    for ($i = $kids.Count - 1; $i -ge 0; $i--) { $stack.Push(@{ El = $kids[$i]; Depth = $it.Depth + 1; ParentId = $id }) }
}
$seconds = [math]::Round($clock.Elapsed.TotalSeconds, 1)

# ---- masking ----
$byId = @{}; foreach ($n in $nodes) { $byId[$n.Id] = $n }
function Test-InData {
    param($Node)
    $p = $Node.ParentId; $k = 0
    while ($p -ge 0 -and $byId.ContainsKey($p) -and $k -lt 80) {
        $a = $byId[$p]
        if (@('DataGrid', 'Table', 'DataItem') -contains $a.ControlType) { return $true }
        if ([string]$a.ClassName -match 'react-autosuggest__suggestions|MuiAutocomplete-listbox') { return $true }
        $p = $a.ParentId; $k++
    }
    return $false
}
function Hide-AuditText {
    param([string]$Text, $Node, [bool]$InData)
    if ([string]::IsNullOrEmpty($Text)) { return '' }
    if (Test-KnownLabel -Text $Text) { return $Text }
    foreach ($s in $sensitive) { if ($Text.IndexOf($s, [StringComparison]::OrdinalIgnoreCase) -ge 0) { return ('<masked:sensitive len=' + $Text.Length + '>') } }
    if ($InData -or @('DataItem', 'Edit') -contains $Node.ControlType) { return ('<masked:data len=' + $Text.Length + '>') }
    $t = ($Text -replace $shortcutRegex, '')
    if ($t -match '\d{3,}|@|\d[\d,]*\.\d{2}\b') { return ('<masked:numeric len=' + $Text.Length + '>') }
    return (Limit-Text -Text $Text -Max 160)
}
$masked = @()
foreach ($n in $nodes) {
    $inData = Test-InData -Node $n
    $masked += [pscustomobject]@{ Id = $n.Id; ParentId = $n.ParentId; Depth = $n.Depth; ControlType = $n.ControlType
        Name = (Hide-AuditText -Text $n.Name -Node $n -InData $inData); HelpText = (Hide-AuditText -Text $n.HelpText -Node $n -InData $inData)
        AccessKey = $n.AccessKey; AcceleratorKey = $n.AcceleratorKey; AutomationId = $n.AutomationId
        ClassName = (Get-StableClassTokens -ClassName $n.ClassName); Enabled = $n.Enabled; Offscreen = $n.Offscreen; HasFocus = $n.HasFocus
        X = $n.X; Y = $n.Y; W = $n.W; H = $n.H; Patterns = $n.Patterns; PatternDetail = $n.PatternDetail; InData = $inData }
}

$dir = Join-Path $OutRoot $Name
New-Item -ItemType Directory -Force -Path $dir | Out-Null
Save-Json -Object $masked -Path (Join-Path $dir 'tree-masked.json') -Depth 3
$inter = @($masked | Where-Object { @('Button', 'MenuItem', 'Edit', 'ComboBox', 'CheckBox', 'RadioButton', 'TabItem', 'Hyperlink', 'ListItem', 'SplitButton', 'Menu') -contains $_.ControlType -or $_.Patterns -match 'Invoke' })
$inter | Select-Object Id, ControlType, Name, HelpText, AutomationId, Patterns, PatternDetail, Enabled, Offscreen, X, Y, W, H, InData |
    Export-Csv -LiteralPath (Join-Path $dir 'interactive.csv') -NoTypeInformation -Encoding UTF8
$labels = @($masked | Where-Object { $_.Name -and $_.Name -notlike '<masked*' -and -not $_.Offscreen } | ForEach-Object { $_.ControlType + "`t" + $_.Name } | Sort-Object -Unique)
Write-Utf8File -Path (Join-Path $dir 'labels.txt') -Text ($labels -join "`r`n")
$sc = @($masked | Where-Object { ($_.Name -match $shortcutRegex) -or ($_.HelpText -match $shortcutRegex) -or $_.AccessKey -or $_.AcceleratorKey } |
    ForEach-Object { $_.ControlType + "`tName=" + $_.Name + "`tHelp=" + $_.HelpText + "`tAccess=" + $_.AccessKey + "`tAccel=" + $_.AcceleratorKey + "`tId=" + $_.AutomationId } | Sort-Object -Unique)
Write-Utf8File -Path (Join-Path $dir 'shortcuts.txt') -Text ($sc -join "`r`n")
$meta = [pscustomobject]@{ Screen = $Name; Captured = (Get-Date -Format 'yyyy-MM-dd HH:mm:ss'); Nodes = $nodes.Count; Seconds = $seconds
    MainPid = $proc.MainPid; Excluded = @($proc.ExcludedProcesses).Count; Version = $proc.ProductVersion }
Save-Json -Object $meta -Path (Join-Path $dir 'meta.json') -Depth 2
if ($RawDir) {
    New-Item -ItemType Directory -Force -Path $RawDir | Out-Null
    Save-Json -Object $nodes.ToArray() -Path (Join-Path $RawDir ($Name + '.json')) -Depth 3
}
Write-Host ('captured ' + $Name + ': ' + $nodes.Count + ' nodes in ' + $seconds + 's; interactive=' + $inter.Count + '; shortcut-texts=' + $sc.Count)
