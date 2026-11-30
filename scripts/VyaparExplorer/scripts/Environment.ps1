# Environment.ps1 - read-only discovery of the Vyapar process, install folder and Win32 windows.
# Reads: process list (WMI), registry Uninstall keys, install-folder file NAMES, window titles/classes.
# Does NOT read: Vyapar database, company files, AppData data folders, or any document content.

$script:ClassHints = @(
    @{ Pattern = '^Chrome_WidgetWin_\d'; Hint = 'Chromium / Electron / CEF top-level window (web-based UI)' },
    @{ Pattern = '^Chrome_RenderWidgetHostHWND'; Hint = 'Chromium renderer host (web content area)' },
    @{ Pattern = '^Intermediate D3D Window'; Hint = 'Chromium GPU compositor surface' },
    @{ Pattern = '^WindowsForms10\.'; Hint = '.NET WinForms control' },
    @{ Pattern = '^HwndWrapper\['; Hint = 'WPF window' },
    @{ Pattern = '^Qt\d*(QWindow|\d*QWindow)|^Qt5|^Qt6'; Hint = 'Qt toolkit' },
    @{ Pattern = '^SunAwt|^javax'; Hint = 'Java AWT/Swing' },
    @{ Pattern = '^T(Application|Form\w*|MainForm)$'; Hint = 'Delphi / VCL' },
    @{ Pattern = '^Afx:'; Hint = 'MFC application' },
    @{ Pattern = 'FLUTTER_RUNNER_WIN32_WINDOW'; Hint = 'Flutter desktop' },
    @{ Pattern = '^ApplicationFrameWindow|^Windows\.UI\.Core\.CoreWindow'; Hint = 'UWP / WinUI' },
    @{ Pattern = '^WebView2|^Chrome_WidgetWin_0'; Hint = 'Possible WebView2 / embedded Chromium' }
)

$script:ModuleHintRegex = 'libcef|chrome_elf|electron|msedgewebview2|webview2loader|Qt[56]Core|Qt[56]Gui|mscoree|coreclr|clrjit|PresentationCore|System\.Windows\.Forms|jvm\.dll|flutter_windows|python\d+\.dll|node\.dll|vcl\d*\.bpl|rtl\d*\.bpl'

function Get-TargetProcesses {
    param(
        [string]$NamePattern,
        [int[]]$ProcessIds
    )
    $all = @(Get-CimInstance -ClassName Win32_Process -ErrorAction Stop)
    $selected = New-Object System.Collections.Generic.List[object]
    $selectedIds = @{}
    foreach ($p in $all) {
        if ([int]$p.ProcessId -eq $PID) { continue }
        $hit = $false
        if ($ProcessIds -and ($ProcessIds -contains [int]$p.ProcessId)) { $hit = $true }
        if ($p.Name -and ($p.Name -match $NamePattern)) { $hit = $true }
        if ($p.ExecutablePath -and ($p.ExecutablePath -match $NamePattern)) { $hit = $true }
        if ($hit) {
            $selected.Add($p)
            $selectedIds[[int]$p.ProcessId] = $true
        }
    }
    # include direct children of matched processes (helper / embedded-browser processes), up to 3 levels
    for ($round = 0; $round -lt 3; $round++) {
        $added = $false
        foreach ($p in $all) {
            $pidv = [int]$p.ProcessId
            if ($pidv -eq $PID) { continue }
            if ($selectedIds.ContainsKey($pidv)) { continue }
            if ($selectedIds.ContainsKey([int]$p.ParentProcessId)) {
                $selected.Add($p)
                $selectedIds[$pidv] = $true
                $added = $true
            }
        }
        if (-not $added) { break }
    }
    return $selected.ToArray()
}

function Get-CommandLineFlags {
    param([string]$CommandLine)
    if ([string]::IsNullOrEmpty($CommandLine)) { return '' }
    $flags = @()
    foreach ($m in [regex]::Matches($CommandLine, '(?<=\s)--?[A-Za-z][\w\-]*')) {
        $flags += $m.Value
    }
    return ($flags -join ' ')
}

function Get-ProcessReport {
    param($Targets)
    $rows = @()
    foreach ($p in $Targets) {
        $title = ''
        try {
            $gp = Get-Process -Id ([int]$p.ProcessId) -ErrorAction Stop
            $title = Limit-Text -Text $gp.MainWindowTitle -Max 60
        } catch { }
        $ws = 0
        if ($p.WorkingSetSize) { $ws = [math]::Round(([double]$p.WorkingSetSize) / 1MB, 1) }
        $rows += [pscustomobject]@{
            Pid                 = [int]$p.ProcessId
            ParentPid           = [int]$p.ParentProcessId
            Name                = $p.Name
            ExecutablePath      = $p.ExecutablePath
            SessionId           = $p.SessionId
            Threads             = $p.ThreadCount
            WorkingSetMB        = $ws
            Started             = $p.CreationDate
            CommandLineFlagsOnly = (Get-CommandLineFlags -CommandLine $p.CommandLine)
            MainWindowTitle     = $title
        }
    }
    return $rows
}

function Get-FileVersionReport {
    param([string]$ExePath)
    if ([string]::IsNullOrEmpty($ExePath)) { return $null }
    try {
        $vi = (Get-Item -LiteralPath $ExePath -ErrorAction Stop).VersionInfo
        return [pscustomobject]@{
            Path             = $ExePath
            ProductName      = $vi.ProductName
            FileDescription  = $vi.FileDescription
            CompanyName      = $vi.CompanyName
            FileVersion      = $vi.FileVersion
            ProductVersion   = $vi.ProductVersion
            OriginalFilename = $vi.OriginalFilename
        }
    } catch {
        return [pscustomobject]@{ Path = $ExePath; Error = $_.Exception.Message }
    }
}

function Get-UninstallEntries {
    param([string]$NamePattern)
    $keys = @(
        'HKLM:\SOFTWARE\Microsoft\Windows\CurrentVersion\Uninstall\*',
        'HKLM:\SOFTWARE\WOW6432Node\Microsoft\Windows\CurrentVersion\Uninstall\*',
        'HKCU:\SOFTWARE\Microsoft\Windows\CurrentVersion\Uninstall\*'
    )
    $rows = @()
    foreach ($k in $keys) {
        try {
            foreach ($e in @(Get-ItemProperty -Path $k -ErrorAction SilentlyContinue)) {
                if ($e.DisplayName -and ($e.DisplayName -match $NamePattern)) {
                    $rows += [pscustomobject]@{
                        Hive            = $k.Substring(0, 4)
                        DisplayName     = $e.DisplayName
                        DisplayVersion  = $e.DisplayVersion
                        Publisher       = $e.Publisher
                        InstallLocation = $e.InstallLocation
                        InstallDate     = $e.InstallDate
                    }
                }
            }
        } catch { }
    }
    return $rows
}

function Get-InstallFolderCandidates {
    param([string]$NamePattern)
    $roots = @(
        $env:ProgramFiles,
        ${env:ProgramFiles(x86)},
        (Join-Path $env:LOCALAPPDATA 'Programs')
    )
    $rows = @()
    foreach ($r in $roots) {
        if ([string]::IsNullOrEmpty($r)) { continue }
        if (-not (Test-Path -LiteralPath $r)) { continue }
        try {
            foreach ($d in @(Get-ChildItem -LiteralPath $r -Directory -ErrorAction SilentlyContinue)) {
                if ($d.Name -match $NamePattern) { $rows += $d.FullName }
            }
        } catch { }
    }
    return $rows
}

function Get-InstallFolderReport {
    param([string]$Folder)
    if ([string]::IsNullOrEmpty($Folder) -or -not (Test-Path -LiteralPath $Folder)) { return $null }
    $top = @()
    try {
        foreach ($i in @(Get-ChildItem -LiteralPath $Folder -Force -ErrorAction SilentlyContinue | Select-Object -First 300)) {
            $sz = $null
            if (-not $i.PSIsContainer) { $sz = $i.Length }
            $top += [pscustomobject]@{ Name = $i.Name; IsFolder = [bool]$i.PSIsContainer; SizeBytes = $sz }
        }
    } catch { }
    $res = @()
    $resPath = Join-Path $Folder 'resources'
    if (Test-Path -LiteralPath $resPath) {
        try {
            foreach ($i in @(Get-ChildItem -LiteralPath $resPath -Force -ErrorAction SilentlyContinue | Select-Object -First 100)) {
                $res += $i.Name
            }
        } catch { }
    }
    $names = @($top | ForEach-Object { $_.Name })
    $markers = @()
    if ($names -contains 'resources' -and ($res -contains 'app.asar' -or $res -contains 'app')) { $markers += 'resources\app.asar or resources\app present (Electron-style packaging)' }
    if ($names -contains 'libcef.dll') { $markers += 'libcef.dll (Chromium Embedded Framework)' }
    if ($names -contains 'chrome_elf.dll') { $markers += 'chrome_elf.dll (Chromium/Electron)' }
    if (@($names | Where-Object { $_ -like '*.pak' }).Count -gt 0) { $markers += '*.pak files (Chromium resources)' }
    if (@($names | Where-Object { $_ -like 'Qt?Core.dll' }).Count -gt 0) { $markers += 'Qt*Core.dll (Qt toolkit)' }
    if (@($names | Where-Object { $_ -like '*.jar' }).Count -gt 0) { $markers += '*.jar (Java)' }
    if ($names -contains 'flutter_windows.dll') { $markers += 'flutter_windows.dll (Flutter)' }
    if (@($names | Where-Object { $_ -like 'python*.dll' }).Count -gt 0) { $markers += 'python*.dll (embedded Python)' }
    if (@($names | Where-Object { $_ -like 'WebView2Loader*.dll' }).Count -gt 0) { $markers += 'WebView2Loader.dll (WebView2)' }
    return [pscustomobject]@{
        Folder        = $Folder
        TopLevel      = $top
        ResourcesList = $res
        Markers       = $markers
    }
}

function Get-Win32WindowReport {
    param([int[]]$Pids)
    $rows = @()
    foreach ($h in [VyNative]::TopLevel()) {
        $pidv = [int][VyNative]::PidOf($h)
        if ($Pids -notcontains $pidv) { continue }
        $rect = [VyNative]::Rect($h)
        $rectText = ''
        if ($rect) { $rectText = ('{0},{1},{2},{3}' -f $rect[0], $rect[1], $rect[2], $rect[3]) }
        $classCounts = @{}
        foreach ($c in [VyNative]::Children($h)) {
            $cn = [VyNative]::ClassOf($c)
            if ($classCounts.ContainsKey($cn)) { $classCounts[$cn] = $classCounts[$cn] + 1 } else { $classCounts[$cn] = 1 }
        }
        $childSummary = @()
        foreach ($k in ($classCounts.Keys | Sort-Object)) { $childSummary += ('{0} x{1}' -f $k, $classCounts[$k]) }
        $rows += [pscustomobject]@{
            Hwnd              = ('0x{0:X}' -f $h.ToInt64())
            Pid               = $pidv
            Class             = [VyNative]::ClassOf($h)
            Title             = (Limit-Text -Text ([VyNative]::Title($h)) -Max 60)
            Visible           = [VyNative]::Visible($h)
            RectLTRB          = $rectText
            ChildWindowClasses = ($childSummary -join ' | ')
        }
    }
    return $rows
}

function Get-TechnologyHints {
    param($WindowRows, $InstallReport, [string[]]$ModuleNames)
    $hints = @()
    foreach ($w in $WindowRows) {
        $classes = @($w.Class)
        if ($w.ChildWindowClasses) {
            foreach ($part in ($w.ChildWindowClasses -split ' \| ')) { $classes += ($part -replace ' x\d+$', '') }
        }
        foreach ($c in $classes) {
            foreach ($h in $script:ClassHints) {
                if ($c -match $h.Pattern) { $hints += ('window class "' + $c + '": ' + $h.Hint) }
            }
        }
    }
    if ($InstallReport) { foreach ($m in $InstallReport.Markers) { $hints += ('install folder: ' + $m) } }
    foreach ($m in $ModuleNames) { $hints += ('loaded module: ' + $m) }
    return @($hints | Select-Object -Unique)
}

function Invoke-EnvironmentScan {
    param(
        [string]$NamePattern,
        [int[]]$ProcessIds,
        [string]$OutFolder
    )
    Write-Log 'Environment scan: looking for Vyapar processes (read-only)...'
    $targets = @(Get-TargetProcesses -NamePattern $NamePattern -ProcessIds $ProcessIds)
    $procReport = @(Get-ProcessReport -Targets $targets)
    Save-Json -Object $procReport -Path (Join-Path $OutFolder 'processes.json') -Depth 4
    Write-Log ('Matched processes: ' + $procReport.Count)

    $pids = @($procReport | ForEach-Object { $_.Pid })

    $exePaths = @($procReport | Where-Object { $_.ExecutablePath } | ForEach-Object { $_.ExecutablePath } | Select-Object -Unique)
    $versions = @()
    foreach ($e in $exePaths) { $versions += (Get-FileVersionReport -ExePath $e) }
    Save-Json -Object $versions -Path (Join-Path $OutFolder 'executables.json') -Depth 4

    $uninstall = @(Get-UninstallEntries -NamePattern $NamePattern)
    Save-Json -Object $uninstall -Path (Join-Path $OutFolder 'installed-programs.json') -Depth 4

    $folderCandidates = @(Get-InstallFolderCandidates -NamePattern $NamePattern)
    Save-Json -Object $folderCandidates -Path (Join-Path $OutFolder 'install-folder-candidates.json') -Depth 3

    $installFolder = $null
    if ($exePaths.Count -gt 0) { $installFolder = Split-Path -Parent $exePaths[0] }
    elseif ($uninstall.Count -gt 0 -and $uninstall[0].InstallLocation) { $installFolder = $uninstall[0].InstallLocation }
    elseif ($folderCandidates.Count -gt 0) { $installFolder = $folderCandidates[0] }
    $installReport = $null
    if ($installFolder) {
        $installReport = Get-InstallFolderReport -Folder $installFolder
        Save-Json -Object $installReport -Path (Join-Path $OutFolder 'install-folder.json') -Depth 5
    }

    $winReport = @()
    if ($pids.Count -gt 0) { $winReport = @(Get-Win32WindowReport -Pids $pids) }
    Save-Json -Object $winReport -Path (Join-Path $OutFolder 'win32-windows.json') -Depth 4
    Write-Log ('Win32 top-level windows for matched processes: ' + $winReport.Count)

    $moduleHits = @()
    $checked = 0
    foreach ($pidv in $pids) {
        if ($checked -ge 6) { break }
        $checked++
        try {
            $gp = Get-Process -Id $pidv -ErrorAction Stop
            foreach ($m in $gp.Modules) {
                if ($m.ModuleName -match $script:ModuleHintRegex) { $moduleHits += $m.ModuleName }
            }
        } catch { }
    }
    $moduleHits = @($moduleHits | Select-Object -Unique)

    $hints = @(Get-TechnologyHints -WindowRows $winReport -InstallReport $installReport -ModuleNames $moduleHits)
    Save-Json -Object $hints -Path (Join-Path $OutFolder 'technology-hints.json') -Depth 3
    foreach ($h in $hints) { Write-Log ('Technology hint (not conclusive): ' + $h) }

    if ($procReport.Count -eq 0) {
        Write-Log 'No Vyapar process found. Start Vyapar, open a company, then run again (or pass -ProcessNamePattern / -TargetPid).' 'WARN'
    }
    return [pscustomobject]@{
        Pids          = $pids
        ProcessCount  = $procReport.Count
        WindowCount   = $winReport.Count
        Hints         = $hints
        InstallFolder = $installFolder
    }
}
