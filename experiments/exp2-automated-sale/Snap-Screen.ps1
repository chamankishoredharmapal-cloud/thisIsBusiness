# Snap-Screen.ps1 - READ-ONLY screen capture for the operator (used because computer-use screenshots are
# masked by full-screen overlay windows). Copies screen pixels to a PNG in a TEMP folder outside the project.
# Sends no input. Images may show test-company data, so they are never stored under E:\vyaparDOC.
param([Parameter(Mandatory = $true)][string]$OutFile, [double]$Scale = 0.6, [int]$X = 0, [int]$Y = 0, [int]$W = 1920, [int]$H = 1080)
Add-Type -AssemblyName System.Drawing
$bmp = New-Object System.Drawing.Bitmap($W, $H)
$g = [System.Drawing.Graphics]::FromImage($bmp)
try {
    $g.CopyFromScreen($X, $Y, 0, 0, (New-Object System.Drawing.Size($W, $H)))
    $sw = [int]($W * $Scale); $sh = [int]($H * $Scale)
    $small = New-Object System.Drawing.Bitmap($sw, $sh)
    $g2 = [System.Drawing.Graphics]::FromImage($small)
    $g2.InterpolationMode = [System.Drawing.Drawing2D.InterpolationMode]::HighQualityBicubic
    $g2.DrawImage($bmp, 0, 0, $sw, $sh)
    $small.Save($OutFile, [System.Drawing.Imaging.ImageFormat]::Png)
    $g2.Dispose(); $small.Dispose()
    Write-Output $OutFile
} finally { $g.Dispose(); $bmp.Dispose() }
