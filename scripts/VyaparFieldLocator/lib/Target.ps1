# Target.ps1 - find the real, visible Vyapar window. Read-only.
# Reads the process list (CIM) and the top-level UI Automation windows. It never activates,
# restores, moves or brings any window forward.
#
# Evidence (explorer run): VyaparApp.exe spawns, via one of its child processes, a separate
# Chromium (chrome.exe under ...\.chromium-browser-snapshots\...) started with --enable-automation
# and headless flags. Those processes are EXCLUDED here and are never inspected.

function Get-VyaparProcessInfo {
    param(
        [string]$ProcessName = 'VyaparApp.exe',
        [string]$ExePath
    )
    $all = @(Get-CimInstance -ClassName Win32_Process -ErrorAction Stop)
    $vy = @()
    foreach ($p in $all) {
        if ($p.Name -ne $ProcessName) { continue }
        if (-not $p.ExecutablePath) { continue }
        if ($ExePath -and ($p.ExecutablePath -ne $ExePath)) { continue }
        if ($p.ExecutablePath -like '*\.chromium-browser-snapshots\*') { continue }
        $vy += $p
    }
    $vyIds = @{}
    foreach ($p in $vy) { $vyIds[[int]$p.ProcessId] = $true }

    # Every descendant of a Vyapar process that is NOT VyaparApp.exe is excluded and only reported.
    $excluded = @()
    $seen = @{}
    foreach ($k in $vyIds.Keys) { $seen[$k] = $true }
    for ($round = 0; $round -lt 6; $round++) {
        $added = $false
        foreach ($p in $all) {
            $id = [int]$p.ProcessId
            if ($seen.ContainsKey($id)) { continue }
            if ($seen.ContainsKey([int]$p.ParentProcessId)) {
                $seen[$id] = $true
                $added = $true
                $cmd = [string]$p.CommandLine
                $excluded += [pscustomobject]@{
                    Pid                = $id
                    ParentPid          = [int]$p.ParentProcessId
                    Name               = $p.Name
                    ExecutablePath     = $p.ExecutablePath
                    AutomationFlagged  = ($cmd -match '--enable-automation')
                    HeadlessFlagged    = ($cmd -match '--headless')
                    Reason             = 'child of Vyapar but not VyaparApp.exe'
                }
            }
        }
        if (-not $added) { break }
    }
    $mainPid = $null
    foreach ($p in $vy) {
        if (-not $vyIds.ContainsKey([int]$p.ParentProcessId)) { $mainPid = [int]$p.ProcessId }
    }
    $exe = $null
    if ($vy.Count -gt 0) { $exe = $vy[0].ExecutablePath }
    $version = $null
    if ($exe) { try { $version = (Get-Item -LiteralPath $exe).VersionInfo.ProductVersion } catch { } }
    return [pscustomobject]@{
        VyaparPids        = @($vyIds.Keys | Sort-Object)
        MainPid           = $mainPid
        ExecutablePath    = $exe
        ProductVersion    = $version
        ExcludedProcesses = $excluded
    }
}

function Get-VyaparTargetWindow {
    param($ProcInfo)
    $result = [ordered]@{
        Status     = ''
        Element    = $null
        Candidates = @()
        Message    = ''
    }
    $pidSet = @{}
    foreach ($p in $ProcInfo.VyaparPids) { $pidSet[[int]$p] = $true }
    $exSet = @{}
    foreach ($e in $ProcInfo.ExcludedProcesses) { $exSet[[int]$e.Pid] = $true }

    $root = [System.Windows.Automation.AutomationElement]::RootElement
    $kids = $root.FindAll([System.Windows.Automation.TreeScope]::Children, [System.Windows.Automation.Condition]::TrueCondition)
    $usable = @()
    foreach ($k in $kids) {
        $info = $null
        try {
            $c = $k.Current
            $info = [pscustomobject]@{
                Pid       = [int]$c.ProcessId
                Name      = $c.Name
                ClassName = $c.ClassName
                Offscreen = $c.IsOffscreen
                Hwnd      = ('0x{0:X}' -f $c.NativeWindowHandle)
                Rect      = ('{0},{1},{2}x{3}' -f [int]$c.BoundingRectangle.X, [int]$c.BoundingRectangle.Y, [int]$c.BoundingRectangle.Width, [int]$c.BoundingRectangle.Height)
                X         = $c.BoundingRectangle.X
                W         = $c.BoundingRectangle.Width
                H         = $c.BoundingRectangle.Height
                Verdict   = ''
            }
        } catch { continue }
        if ($exSet.ContainsKey($info.Pid)) { $info.Verdict = 'excluded process'; $result.Candidates += $info; continue }
        if (-not $pidSet.ContainsKey($info.Pid)) { continue }
        if ($info.ClassName -ne 'Chrome_WidgetWin_1') { $info.Verdict = 'not a Chrome_WidgetWin_1 window'; $result.Candidates += $info; continue }
        if ($info.Offscreen -or $info.X -le -30000) { $info.Verdict = 'minimized / offscreen'; $result.Candidates += $info; continue }
        if ($info.W -lt 200 -or $info.H -lt 200) { $info.Verdict = 'too small'; $result.Candidates += $info; continue }
        $info.Verdict = 'usable'
        $result.Candidates += $info
        $usable += [pscustomobject]@{ Info = $info; El = $k }
    }
    if ($usable.Count -eq 1) {
        $result.Status = 'OK'; $result.Element = $usable[0].El
    }
    elseif ($usable.Count -gt 1) {
        $named = @($usable | Where-Object { $_.Info.Name -eq 'VyaparApp' })
        if ($named.Count -eq 1) {
            $result.Status = 'OK'; $result.Element = $named[0].El
            $result.Message = 'Several usable windows; picked the one titled VyaparApp.'
        } else {
            $result.Status = 'AMBIGUOUS'; $result.Message = 'More than one visible Vyapar window. Close extra windows manually and rerun.'
        }
    }
    else {
        $min = @($result.Candidates | Where-Object { $_.Verdict -eq 'minimized / offscreen' })
        if ($ProcInfo.VyaparPids.Count -eq 0) { $result.Status = 'NO_PROCESS'; $result.Message = 'VyaparApp.exe is not running.' }
        elseif ($min.Count -gt 0) { $result.Status = 'MINIMIZED'; $result.Message = 'The Vyapar window is minimized. Restore it yourself (this tool will not), then rerun.' }
        else { $result.Status = 'NO_WINDOW'; $result.Message = 'No visible Vyapar window found.' }
    }
    return [pscustomobject]$result
}
