# Report.ps1 - writes the run summary and zips the run folder. Touches only the output folder.

function Write-RunSummary {
    param(
        $EnvInfo,
        [string]$Path
    )
    $sb = New-Object System.Text.StringBuilder
    [void]$sb.AppendLine('VyaparExplorer run summary')
    [void]$sb.AppendLine('==========================')
    [void]$sb.AppendLine('Tool version      : ' + $script:ToolVersion)
    [void]$sb.AppendLine('Run folder        : ' + $script:RunFolder)
    [void]$sb.AppendLine('Machine           : ' + $env:COMPUTERNAME)
    [void]$sb.AppendLine('Windows           : ' + [System.Environment]::OSVersion.VersionString)
    [void]$sb.AppendLine('PowerShell        : ' + $PSVersionTable.PSVersion.ToString())
    [void]$sb.AppendLine('Run as admin      : ' + (Test-IsAdmin))
    [void]$sb.AppendLine('Mode              : ' + $script:Mode)
    [void]$sb.AppendLine('Tree view         : ' + $script:View)
    [void]$sb.AppendLine('Name redaction    : ' + $(if ($script:NoRedaction) { 'OFF (-NoRedaction)' } else { 'ON' }))
    [void]$sb.AppendLine('')
    if ($EnvInfo) {
        [void]$sb.AppendLine('ENVIRONMENT')
        [void]$sb.AppendLine('  Matched processes : ' + $EnvInfo.ProcessCount)
        [void]$sb.AppendLine('  Win32 windows     : ' + $EnvInfo.WindowCount)
        [void]$sb.AppendLine('  Install folder    : ' + $EnvInfo.InstallFolder)
        [void]$sb.AppendLine('  Technology hints (NOT conclusive):')
        foreach ($h in $EnvInfo.Hints) { [void]$sb.AppendLine('    - ' + $h) }
        [void]$sb.AppendLine('')
    }
    [void]$sb.AppendLine('STAGES CAPTURED: ' + $script:StageResults.Count)
    foreach ($s in $script:StageResults) {
        [void]$sb.AppendLine('')
        [void]$sb.AppendLine('Stage: ' + $s.Stage + '   (' + $s.When + ')')
        foreach ($w in $s.Windows) {
            [void]$sb.AppendLine('  window ' + $w.Index + ' class=' + $w.Class + ' nodes=' + $w.Nodes + ' withAutomationId=' + $w.NodesWithAutomationId + ' withName=' + $w.NodesWithName + ' candidates=' + $w.Candidates)
            [void]$sb.AppendLine('    frameworks : ' + $w.FrameworkIds)
            [void]$sb.AppendLine('    top types  : ' + $w.TopControlTypes)
            if ($w.StopReason) { [void]$sb.AppendLine('    NOTE: capture stopped early: ' + $w.StopReason) }
        }
        $byCat = @{}
        foreach ($c in $s.Candidates) {
            foreach ($cat in ($c.Category -split ';')) {
                if ($byCat.ContainsKey($cat)) { $byCat[$cat] = $byCat[$cat] + 1 } else { $byCat[$cat] = 1 }
            }
        }
        $line = @()
        foreach ($k in ($byCat.Keys | Sort-Object)) { $line += ($k + '=' + $byCat[$k]) }
        [void]$sb.AppendLine('  candidate counts: ' + ($line -join ', '))
    }
    [void]$sb.AppendLine('')
    [void]$sb.AppendLine('These counts describe what was FOUND in the UI Automation tree only. They are not conclusions.')
    [void]$sb.AppendLine('Review ui-tree and screenshots for private data before sharing anything outside your PC.')
    Write-Utf8File -Path $Path -Text $sb.ToString()
}

function New-RunZip {
    param(
        [string]$RunFolder,
        [string]$OutputRoot
    )
    try {
        Add-Type -AssemblyName System.IO.Compression.FileSystem
        $zip = Join-Path $OutputRoot ('VyaparExplorer-' + $script:RunStamp + '.zip')
        [System.IO.Compression.ZipFile]::CreateFromDirectory($RunFolder, $zip)
        return $zip
    } catch {
        Write-Log ('Could not create zip: ' + $_.Exception.Message + ' (copy the run folder instead).') 'WARN'
        return $null
    }
}
