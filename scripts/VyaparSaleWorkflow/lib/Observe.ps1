# Observe.ps1 - builds a normalised observation of the Vyapar window from VyaparFieldLocatorV2's analysis.
# Read-only. The same structure is produced from live UIA and from saved trees / exp2 evidence (offline tests).

$script:WfFieldKeys = @('partyField', 'partyPhone', 'invoiceNumber', 'invoiceDate', 'stateOfSupply', 'creditCashSwitch', 'firmSelector',
    'roundOffToggle', 'roundOffAmount', 'total', 'received', 'balance', 'paymentType', 'save', 'saveOrShare')
$script:WfRowCols = @('item', 'qty', 'unit', 'rate', 'discountPercent', 'discountAmount', 'taxPercent', 'taxAmount', 'amount')

function ConvertTo-Observation {
    param($Analysis, $Index, [string]$Step, $Windows, [bool]$InFront, $Visual, [int]$NodeCount)
    $fields = @()
    $keys = @($script:WfFieldKeys)
    foreach ($m in @($Analysis.Modules | Where-Object { $_.Module -eq 'Sale' })) { foreach ($r in @($m.RowNumbers)) { foreach ($c in $script:WfRowCols) { $keys += ('row' + $r + '.' + $c) } } }
    foreach ($k in $keys) {
        $rec = @($Analysis.Controls | Where-Object { $_.Module -eq 'Sale' -and $_.Key -eq $k })
        if (-not $rec.Count) { continue }
        $r = $rec[0]; $n = $null; if ($null -ne $r.NodeId) { $n = $Index.ById[[int]$r.NodeId] }
        $val = $null; $toggle = $null; $ro = $null; $en = $null; $focus = $null; $name = $null; $aid = ''
        if ($n) {
            if ($n.PSObject.Properties['ValueText']) { $val = $n.ValueText }
            $toggle = Get-DetailValue $n 'Toggle.State'; $ro = Get-DetailValue $n 'Value.IsReadOnly'; $en = $n.Enabled; $focus = $n.HasKeyboardFocus; $name = $n.Name; $aid = $n.AutomationId
        }
        $fields += [pscustomobject]@{ Key = $k; Status = $r.Status; Value = $val; Toggle = $toggle; ReadOnly = $ro; Enabled = $en; HasFocus = $focus; Name = $name; AutomationId = $aid; Display = $r.DisplayText; NodeId = $r.NodeId }
    }
    $sugg = @()
    foreach ($li in @($Index.All | Where-Object { $_.ControlType -eq 'ListItem' -and [string]$_.AutomationId -like 'react-autowhatever-*-section-*-item-*' -and (Test-HasRect $_) })) {
        $texts = @(Get-DescendantNodes -Index $Index -Id ([int]$li.Id) | Where-Object { $_.ControlType -eq 'Text' -and ([string]$_.Name).Trim() } | ForEach-Object { [string]$_.Name })
        $s = [pscustomobject]@{ AutomationId = $li.AutomationId; Name = $li.Name; FirstText = $(if ($texts.Count) { $texts[0] } else { '' }); Texts = ($texts -join ' | '); IsAddRow = $false; Rect = @($li.X, $li.Y, $li.W, $li.H); Highlighted = ([string]$li.ClassName -match 'suggestion--highlighted') }
        $s.IsAddRow = Test-IsAddRow $s
        $sugg += $s
    }
    $sale = @($Analysis.Modules | Where-Object { $_.Module -eq 'Sale' })
    $hdr = @(); $tab = ''
    if ($sale.Count) {
        foreach ($n in @(Get-DescendantNodes -Index $Index -Id ([int]$sale[0].ContainerNode))) {
            if ($n.ControlType -eq 'Text' -and (Test-HasRect $n) -and [double]$n.Y -lt 470 -and [double]$n.X -lt 1100 -and ([string]$n.Name).Trim()) { $hdr += $n }
        }
        $t = @($hdr | Where-Object { [double]$_.Y -lt 80 } | Sort-Object X | Select-Object -First 1); if ($t.Count) { $tab = [string]$t[0].Name }
    }
    $focusNode = @($Index.All | Where-Object { $_.HasKeyboardFocus -eq $true } | Select-Object -Last 1)
    $active = @($Analysis.Modules | Where-Object { $_.Active })
    return [pscustomobject]@{ Step = $Step; Time = (Get-Date -Format 'yyyy-MM-dd HH:mm:ss.fff'); VyaparInFront = $InFront
        ActiveModule = $(if ($active.Count) { $active[0].Module } else { '' }); Modules = @($Analysis.Modules | ForEach-Object { $_.Module })
        Verdict = $Analysis.Verdict; Decisions = @($Analysis.Decisions); Overlays = @($Analysis.Overlays | ForEach-Object { $_.Kind + ' :: ' + $_.Detail })
        Windows = @($Windows); Visual = $Visual; Nodes = $NodeCount
        Focus = $(if ($focusNode.Count) { $focusNode[0].AutomationId } else { '' })
        TabTitle = $tab; BalShown = (@($hdr | Where-Object { [string]$_.Name -match '^\s*BAL:' }).Count -gt 0)
        HeaderTexts = @($hdr | ForEach-Object { [string]$_.Name }); Suggestions = $sugg; Fields = $fields }
}

function Get-LiveObservation {
    param([hashtable]$Ctx, [string]$Step)
    $proc = Get-VyaparProcessInfo
    $inv = Get-VyaparWindowInventory -ProcInfo $proc
    $fg = Get-ForegroundInfo -ProcInfo $proc
    $Ctx.ProcInfo = $proc
    if ($inv.Status -ne 'OK') {
        return [pscustomobject]@{ Step = $Step; Time = (Get-Date -Format 'yyyy-MM-dd HH:mm:ss.fff'); VyaparInFront = $false; ActiveModule = ''; Modules = @(); Verdict = ('NO_TARGET ' + $inv.Status)
            Decisions = @('STOP: no target window: ' + $inv.Message); Overlays = @(); Windows = @('NO TARGET'); Visual = $null; Nodes = 0; Focus = ''; TabTitle = ''; BalShown = $false; HeaderTexts = @(); Suggestions = @(); Fields = @() }
    }
    $Ctx.Window = $inv.Element
    $cap = Get-LiveNodes -Root $inv.Element
    $vis = [pscustomobject]@{ Available = $false; Reason = 'Vyapar not in front' }
    if ($fg.VyaparHasFocus -and -not $Ctx.NoVisual) {
        $w = @($inv.Windows | Where-Object { $_.Role -eq 'TARGET main window' })[0]
        $vis = Measure-VisualWindow -X ([math]::Max(0, $w.X)) -Y ([math]::Max(0, $w.Y)) -W ($w.W - [math]::Max(0, -$w.X) * 2) -H ($w.H - [math]::Max(0, -$w.Y) * 2)
    }
    $an = Invoke-LocatorV2Analysis -Nodes $cap.Nodes -Visual $vis
    $wins = @($inv.Windows | Where-Object { $_.Role -notlike 'EXCLUDED*' } | ForEach-Object { $_.Role + ' ' + $_.ClassName })
    return (ConvertTo-Observation -Analysis $an -Index $script:CurrentIndex -Step $Step -Windows $wins -InFront $fg.VyaparHasFocus -Visual $(if ($vis.Available) { 'dim=' + $vis.DimFraction + ' shell=' + $vis.ShellDialogLikely } else { $vis.Reason }) -NodeCount $cap.Nodes.Count)
}

# Offline: observation from a saved UIA tree (VyaparExplorer / full-audit / V2 output)
function Get-ObservationFromTree {
    param([string]$Path, [string]$Step = 'offline')
    $nodes = Import-SavedTree -Path $Path
    $an = Invoke-LocatorV2Analysis -Nodes $nodes -Visual ([pscustomobject]@{ Available = $false; Reason = 'offline' })
    return (ConvertTo-Observation -Analysis $an -Index $script:CurrentIndex -Step $Step -Windows @('TARGET main window Chrome_WidgetWin_1') -InFront $true -Visual 'offline' -NodeCount @($nodes).Count)
}

# Offline: observation from exp2 probe evidence (S*.json). Normalises older field names.
function Get-ObservationFromProbeJson {
    param([string]$Path, [hashtable]$Replace = @{})
    $raw = [System.IO.File]::ReadAllText($Path)
    foreach ($k in $Replace.Keys) { $raw = $raw.Replace($k, $Replace[$k]) }
    $p = ConvertFrom-Json -InputObject $raw
    $sugg = @()
    foreach ($s in @($p.Suggestions)) {
        $first = ''; if ($s.PSObject.Properties['FirstText'] -and $s.FirstText) { $first = [string]$s.FirstText } else { $first = (([string]$s.Texts) -split ' \| ')[0] }
        $hl = $false; if ($s.PSObject.Properties['Highlighted']) { $hl = [bool]$s.Highlighted }
        $o = [pscustomobject]@{ AutomationId = $s.AutomationId; Name = $s.Name; FirstText = $first; Texts = $s.Texts; IsAddRow = $false; Rect = $s.Rect; Highlighted = $hl }
        $o.IsAddRow = Test-IsAddRow $o; $sugg += $o
    }
    $hdr = @($p.HeaderTexts | ForEach-Object { (([string]$_) -replace '@-?\d+,-?\d+$', '') })
    $tab = ''; foreach ($h in @($p.HeaderTexts)) { if ([string]$h -match '^(.*)@(-?\d+),(-?\d+)$' -and [int]$Matches[3] -lt 80) { $tab = $Matches[1]; break } }
    $state = [string]$p.State; $active = ''; if ($state -match 'MODULE: (\w+)\*') { $active = $Matches[1] }
    $fields = @(); foreach ($f in @($p.Fields)) { $fields += [pscustomobject]@{ Key = $f.Key; Status = $f.Status; Value = $f.Value; Toggle = $null; ReadOnly = $f.ReadOnly; Enabled = $f.Enabled; HasFocus = $f.HasFocus; Name = $f.Name; AutomationId = $f.AutomationId; Display = $f.Display; NodeId = $null } }
    $focus = ''; if ([string]$p.Focus -match 'id=(\S*)') { $focus = $Matches[1] }
    return [pscustomobject]@{ Step = $p.Step; Time = $p.Time; VyaparInFront = [bool]$p.VyaparInFront; ActiveModule = $active; Modules = $(if ($active) { @($active) } else { @() })
        Verdict = $p.Verdict; Decisions = @($p.Decisions); Overlays = @($p.Overlays); Windows = @($p.Windows); Visual = $p.Visual; Nodes = [int]$p.Nodes
        Focus = $focus; TabTitle = $tab; BalShown = (@($hdr | Where-Object { $_ -match '^\s*BAL:' }).Count -gt 0); HeaderTexts = $hdr; Suggestions = $sugg; Fields = $fields }
}
