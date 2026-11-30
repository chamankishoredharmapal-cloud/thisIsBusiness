# Target.ps1 - find the real visible Vyapar window; inventory every other window; read-only.
# Never activates, restores, moves or brings any window forward.
# Hidden helper processes (Vyapar starts a headless chrome.exe with --enable-automation) are excluded.

function Get-VyaparProcessInfo {
    param([string]$ProcessName = 'VyaparApp.exe', [string]$ExePath)
    $all = @(Get-CimInstance -ClassName Win32_Process -ErrorAction Stop)
    $vy = @()
    foreach ($p in $all) {
        if ($p.Name -ne $ProcessName -or -not $p.ExecutablePath) { continue }
        if ($ExePath -and ($p.ExecutablePath -ne $ExePath)) { continue }
        if ($p.ExecutablePath -like '*\.chromium-browser-snapshots\*') { continue }
        $vy += $p
    }
    $vyIds = @{}
    foreach ($p in $vy) { $vyIds[[int]$p.ProcessId] = $true }
    $excluded = @(); $seen = @{}
    foreach ($k in $vyIds.Keys) { $seen[$k] = $true }
    for ($round = 0; $round -lt 6; $round++) {
        $added = $false
        foreach ($p in $all) {
            $id = [int]$p.ProcessId
            if ($seen.ContainsKey($id) -or -not $seen.ContainsKey([int]$p.ParentProcessId)) { continue }
            $seen[$id] = $true; $added = $true
            $cmd = [string]$p.CommandLine
            $excluded += [pscustomobject]@{ Pid = $id; ParentPid = [int]$p.ParentProcessId; Name = $p.Name; ExecutablePath = $p.ExecutablePath
                AutomationFlagged = ($cmd -match '--enable-automation'); HeadlessFlagged = ($cmd -match '--headless') }
        }
        if (-not $added) { break }
    }
    $mainPid = $null
    foreach ($p in $vy) { if (-not $vyIds.ContainsKey([int]$p.ParentProcessId)) { $mainPid = [int]$p.ProcessId } }
    $exe = $null; if ($vy.Count -gt 0) { $exe = $vy[0].ExecutablePath }
    $ver = $null; if ($exe) { try { $ver = (Get-Item -LiteralPath $exe).VersionInfo.ProductVersion } catch { } }
    return [pscustomobject]@{ VyaparPids = @($vyIds.Keys | Sort-Object); MainPid = $mainPid; ExecutablePath = $exe; ProductVersion = $ver; ExcludedProcesses = $excluded }
}

# Inventory of top-level UIA windows: the target, other Vyapar windows (e.g. native Save dialogs,
# separate dialog windows) and windows owned by excluded helper processes.
function Get-VyaparWindowInventory {
    param($ProcInfo)
    $pidSet = @{}; foreach ($p in $ProcInfo.VyaparPids) { $pidSet[[int]$p] = $true }
    $exSet = @{}; foreach ($e in $ProcInfo.ExcludedProcesses) { $exSet[[int]$e.Pid] = $true }
    $root = [System.Windows.Automation.AutomationElement]::RootElement
    $kids = $root.FindAll([System.Windows.Automation.TreeScope]::Children, [System.Windows.Automation.Condition]::TrueCondition)
    $rows = @(); $usable = @()
    foreach ($k in $kids) {
        try {
            $c = $k.Current
            $wpid = [int]$c.ProcessId
            if (-not $pidSet.ContainsKey($wpid) -and -not $exSet.ContainsKey($wpid)) { continue }
            $r = $c.BoundingRectangle
            $info = [pscustomobject]@{ Pid = $wpid; Name = (Limit-Text -Text $c.Name -Max 60); ClassName = $c.ClassName; Offscreen = $c.IsOffscreen
                X = [int]$r.X; Y = [int]$r.Y; W = [int]$r.Width; H = [int]$r.Height; Hwnd = ('0x{0:X}' -f $c.NativeWindowHandle); Role = '' }
            if ($exSet.ContainsKey($wpid)) { $info.Role = 'EXCLUDED helper process window (ignored)' }
            elseif ($info.ClassName -eq 'Chrome_WidgetWin_1' -and -not $info.Offscreen -and $info.X -gt -30000 -and $info.W -ge 200 -and $info.H -ge 200) {
                $info.Role = 'candidate main window'; $usable += [pscustomobject]@{ Info = $info; El = $k }
            }
            elseif ($info.Offscreen -or $info.X -le -30000) { $info.Role = 'minimized / offscreen Vyapar window' }
            elseif ($info.ClassName -eq '#32770') { $info.Role = 'UNEXPECTED native dialog (e.g. Save/Open/print) owned by Vyapar' }
            else { $info.Role = 'UNEXPECTED additional Vyapar window' }
            $rows += $info
        } catch { }
    }
    $status = ''; $msg = ''; $el = $null
    if ($usable.Count -eq 1) { $status = 'OK'; $el = $usable[0].El; $usable[0].Info.Role = 'TARGET main window' }
    elseif ($usable.Count -gt 1) {
        $named = @($usable | Where-Object { $_.Info.Name -eq 'VyaparApp' })
        if ($named.Count -eq 1) { $status = 'OK'; $el = $named[0].El; $named[0].Info.Role = 'TARGET main window'; $msg = 'Several Vyapar windows; picked the one titled VyaparApp. Others are UNEXPECTED.'
            foreach ($u in $usable) { if ($u.Info.Role -ne 'TARGET main window') { $u.Info.Role = 'UNEXPECTED additional Vyapar window' } } }
        else { $status = 'AMBIGUOUS'; $msg = 'More than one visible Vyapar main window - stop.' }
    }
    elseif ($ProcInfo.VyaparPids.Count -eq 0) { $status = 'NO_PROCESS'; $msg = 'VyaparApp.exe is not running.' }
    elseif (@($rows | Where-Object { $_.Role -like 'minimized*' }).Count -gt 0) { $status = 'MINIMIZED'; $msg = 'Vyapar is minimized. Restore it yourself; this tool will not.' }
    else { $status = 'NO_WINDOW'; $msg = 'No visible Vyapar window.' }
    return [pscustomobject]@{ Status = $status; Message = $msg; Element = $el; Windows = $rows }
}

# Which process owns keyboard focus (a read). Used to decide whether a screenshot shows Vyapar.
function Get-ForegroundInfo {
    param($ProcInfo)
    try {
        $f = [System.Windows.Automation.AutomationElement]::FocusedElement
        if ($null -eq $f) { return [pscustomobject]@{ Pid = $null; VyaparHasFocus = $false; Detail = 'no focused element' } }
        $fp = [int]$f.Current.ProcessId
        return [pscustomobject]@{ Pid = $fp; VyaparHasFocus = (@($ProcInfo.VyaparPids) -contains $fp); Detail = ($f.Current.ControlType.ProgrammaticName -replace '^ControlType\.', '') + ' id=' + $f.Current.AutomationId }
    } catch { return [pscustomobject]@{ Pid = $null; VyaparHasFocus = $false; Detail = 'focus read failed' } }
}
