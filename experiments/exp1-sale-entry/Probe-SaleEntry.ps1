# Probe-SaleEntry.ps1 - READ-ONLY probe for Experiment 1 (blank Sale form).
# Uses VyaparFieldLocatorV2 libraries. Reads UIA properties and pattern PROPERTIES only; sends no input.
# Prints raw values to the console (operator view) and saves a MASKED copy as evidence.
param(
    [Parameter(Mandatory = $true)][string]$Step,
    [string[]]$MaskTerms = @(),
    [string]$EvidenceDir = (Join-Path $PSScriptRoot 'evidence')
)
$ErrorActionPreference = 'Stop'
$v2 = 'E:\vyaparDOC\scripts\VyaparFieldLocatorV2'
foreach ($lib in @('Common.ps1', 'Labels.ps1', 'Target.ps1', 'Capture.ps1', 'Engine.ps1', 'Modules.ps1', 'Dialogs.ps1', 'Visual.ps1')) { . (Join-Path $v2 ('lib\' + $lib)) }
$script:RevealValues = $true; $script:Quiet = $true
Add-Type -AssemblyName UIAutomationClient; Add-Type -AssemblyName UIAutomationTypes

$proc = Get-VyaparProcessInfo
$inv = Get-VyaparWindowInventory -ProcInfo $proc
$fg = Get-ForegroundInfo -ProcInfo $proc
if ($inv.Status -ne 'OK') { Write-Host ('STOP: window ' + $inv.Status); exit 2 }
$cap = Get-LiveNodes -Root $inv.Element
$vis = [pscustomobject]@{ Available = $false; Reason = 'Vyapar not in front' }
if ($fg.VyaparHasFocus) { $w = @($inv.Windows | Where-Object { $_.Role -eq 'TARGET main window' })[0]; $vis = Measure-VisualWindow -X 0 -Y 0 -W ($w.W - 22) -H ($w.H - 22) }
$an = Invoke-LocatorV2Analysis -Nodes $cap.Nodes -Visual $vis
$idx = $script:CurrentIndex

function Get-Rec { param([string]$Key) $r = @($an.Controls | Where-Object { $_.Module -eq 'Sale' -and $_.Key -eq $Key }); if ($r.Count) { return $r[0] } return $null }
function Get-Val {
    param([string]$Key)
    $r = Get-Rec $Key
    if (-not $r) { return [pscustomobject]@{ Key = $Key; Status = '(no record)' } }
    $n = $null; if ($null -ne $r.NodeId) { $n = $idx.ById[[int]$r.NodeId] }
    $val = $null; $name = $null; $ro = $null; $en = $null; $focus = $null; $rect = $null
    if ($n) { $val = $n.ValueText; $name = $n.Name; $ro = (Get-DetailValue $n 'Value.IsReadOnly'); $en = $n.Enabled; $focus = $n.HasKeyboardFocus; $rect = @($n.X, $n.Y, $n.W, $n.H) }
    return [pscustomobject]@{ Key = $Key; Status = $r.Status; ControlType = $r.ControlType; AutomationId = $r.AutomationId; Value = $val; Name = $name; ReadOnly = $ro; Enabled = $en; HasFocus = $focus; Rect = $rect; Display = $r.DisplayText }
}

$keys = 'partyField', 'partyPhone', 'invoiceNumber', 'invoiceDate', 'stateOfSupply', 'row0.item', 'row0.qty', 'row0.unit', 'row0.rate', 'row0.discountPercent', 'row0.discountAmount', 'row0.taxPercent', 'row0.taxAmount', 'row0.amount', 'roundOffAmount', 'total', 'received', 'balance', 'paymentType', 'creditCashSwitch', 'firmSelector'
$fields = @(); foreach ($k in $keys) { $fields += Get-Val $k }

# open suggestion lists: every visible ListItem with its name, rectangle and highlight class
$sugg = @()
foreach ($n in $idx.All) {
    if ([string]$n.ClassName -match 'react-autosuggest__suggestions-container' -and (Test-HasRect $n)) {
        foreach ($li in @(Get-DescendantNodes -Index $idx -Id ([int]$n.Id) | Where-Object { $_.ControlType -eq 'ListItem' -and (Test-HasRect $_) })) {
            $sugg += [pscustomobject]@{ ContainerId = $n.Id; NodeId = $li.Id; Name = $li.Name; AutomationId = $li.AutomationId; Class = (Get-StableClassTokens $li.ClassName); Highlighted = ([string]$li.ClassName -match 'suggestion--highlighted'); Patterns = $li.Patterns; Rect = @($li.X, $li.Y, $li.W, $li.H)
                Texts = ((@(Get-DescendantNodes -Index $idx -Id ([int]$li.Id) | Where-Object { $_.ControlType -eq 'Text' -and ([string]$_.Name).Trim() } | ForEach-Object { $_.Name })) -join ' | ') }
        }
    }
}
# header-area texts (customer block) - used to detect what changes after a real selection
$dlg = @($an.Modules | Where-Object { $_.Module -eq 'Sale' })
$hdr = @()
if ($dlg.Count) {
    foreach ($n in @(Get-DescendantNodes -Index $idx -Id ([int]$dlg[0].ContainerNode))) {
        if ($n.ControlType -eq 'Text' -and (Test-HasRect $n) -and [double]$n.Y -lt 470 -and [double]$n.X -lt 1100 -and ([string]$n.Name).Trim()) { $hdr += ('{0}@{1},{2}' -f $n.Name, $n.X, $n.Y) }
    }
}
$focusNode = @($idx.All | Where-Object { $_.HasKeyboardFocus -eq $true } | Select-Object -Last 1)
$out = [ordered]@{ Step = $Step; Time = (Get-Date -Format 'yyyy-MM-dd HH:mm:ss.fff'); VyaparInFront = $fg.VyaparHasFocus; State = $an.State; Verdict = $an.Verdict
    Decisions = $an.Decisions; Overlays = @($an.Overlays | ForEach-Object { $_.Kind + ' :: ' + $_.Detail }); Windows = @($inv.Windows | ForEach-Object { $_.Role + ' ' + $_.ClassName })
    Visual = $(if ($vis.Available) { 'dim=' + $vis.DimFraction + ' shell=' + $vis.ShellDialogLikely } else { $vis.Reason })
    Focus = $(if ($focusNode.Count) { $focusNode[0].ControlType + ' id=' + $focusNode[0].AutomationId } else { '' }); Fields = $fields; Suggestions = $sugg; HeaderTexts = $hdr; Nodes = $cap.Nodes.Count }

$json = ConvertTo-Json -InputObject $out -Depth 5
Write-Host $json
New-Item -ItemType Directory -Force -Path $EvidenceDir | Out-Null
$masked = $json
foreach ($t in $MaskTerms) { if ($t) { $masked = [regex]::Replace($masked, [regex]::Escape($t), ('<party len=' + $t.Length + '>'), 'IgnoreCase') } }
[System.IO.File]::WriteAllText((Join-Path $EvidenceDir ($Step + '.json')), $masked, (New-Object System.Text.UTF8Encoding($true)))
