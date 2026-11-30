# Watch-AuditFocus.ps1 - READ-ONLY keyboard-focus logger for the tab-order audit.
# Polls AutomationElement.FocusedElement (a read) and logs every change. Sends no input and
# never moves focus itself; the operator presses Tab in Vyapar while this runs.
param(
    [Parameter(Mandatory = $true)][string]$Label,
    [int]$Seconds = 60,
    [int]$PollMs = 150
)
$ErrorActionPreference = 'Stop'
Add-Type -AssemblyName UIAutomationClient
Add-Type -AssemblyName UIAutomationTypes
$out = Join-Path (Split-Path -Parent (Split-Path -Parent $PSScriptRoot)) ('logs\focus-' + $Label + '.csv')
$rows = New-Object System.Collections.Generic.List[object]
$last = ''
$sw = [System.Diagnostics.Stopwatch]::StartNew()
$step = 0
while ($sw.Elapsed.TotalSeconds -lt $Seconds) {
    try {
        $el = [System.Windows.Automation.AutomationElement]::FocusedElement
        if ($null -ne $el) {
            $c = $el.Current
            $name = [string]$c.Name
            $type = ($c.ControlType.ProgrammaticName -replace '^ControlType\.', '')
            if ($type -eq 'Edit' -or $name -match '\d{3,}|@') { $name = '<masked len=' + $name.Length + '>' }
            $key = [string]$c.ProcessId + '|' + $type + '|' + $c.AutomationId + '|' + [int]$c.BoundingRectangle.X + ',' + [int]$c.BoundingRectangle.Y
            if ($key -ne $last) {
                $step++
                $rows.Add([pscustomobject]@{ Step = $step; Ms = [int]$sw.Elapsed.TotalMilliseconds; Pid = $c.ProcessId; ControlType = $type
                    AutomationId = $c.AutomationId; Name = $name; HelpText = [string]$c.HelpText
                    X = [int]$c.BoundingRectangle.X; Y = [int]$c.BoundingRectangle.Y; W = [int]$c.BoundingRectangle.Width; H = [int]$c.BoundingRectangle.Height })
                $last = $key
            }
        }
    } catch { }
    Start-Sleep -Milliseconds $PollMs
}
$rows | Export-Csv -LiteralPath $out -NoTypeInformation -Encoding UTF8
Write-Host ('focus changes logged: ' + $rows.Count + ' -> ' + $out)
