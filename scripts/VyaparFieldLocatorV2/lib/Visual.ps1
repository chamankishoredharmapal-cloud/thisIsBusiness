# Visual.ps1 - screenshot-based fallback for dialogs that UI Automation does not expose.
# Read-only: copies screen pixels (or loads an image file) and analyses them in memory. No input.
# Two detectors, calibrated on 60+ screenshots from the 2026-11-24 audit:
#   1. Dimmed modal overlay  : share of mid-grey low-saturation samples in the content area >= 0.10
#      (normal screens <= 0.033, MUI/Radix modals >= 0.164)
#   2. Vyapar shell confirm  : a red "Ok" pill (5-13 % of width, aspect 1.8-4.2) with a light-grey "Cancel"
#      pill to its right and a white dialog body above it. (3/3 true, 0 false positives in calibration)
#      This dialog does NOT dim the background, so detector 1 cannot see it.

Add-Type -AssemblyName System.Drawing

function Get-PixelBuffer {
    param([System.Drawing.Bitmap]$Bitmap)
    $w = $Bitmap.Width; $h = $Bitmap.Height
    $rect = New-Object System.Drawing.Rectangle(0, 0, $w, $h)
    $data = $Bitmap.LockBits($rect, [System.Drawing.Imaging.ImageLockMode]::ReadOnly, [System.Drawing.Imaging.PixelFormat]::Format32bppArgb)
    try {
        $bytes = New-Object byte[] ($data.Stride * $h)
        [System.Runtime.InteropServices.Marshal]::Copy($data.Scan0, $bytes, 0, $bytes.Length)
        return @{ W = $w; H = $h; Stride = $data.Stride; B = $bytes }
    } finally { $Bitmap.UnlockBits($data) }
}

function Get-Px {
    param($Buf, [int]$X, [int]$Y)
    $o = $Y * $Buf.Stride + $X * 4
    return @([int]$Buf.B[$o + 2], [int]$Buf.B[$o + 1], [int]$Buf.B[$o])
}

function Measure-DimOverlay {
    param($Buf)
    $dim = 0; $tot = 0
    for ($gy = 0; $gy -lt 40; $gy++) {
        for ($gx = 0; $gx -lt 60; $gx++) {
            $x = [int]($Buf.W * (0.20 + 0.78 * $gx / 59)); $y = [int]($Buf.H * (0.10 + 0.78 * $gy / 39))
            $p = Get-Px $Buf $x $y
            $l = 0.299 * $p[0] + 0.587 * $p[1] + 0.114 * $p[2]
            $s = ([math]::Max($p[0], [math]::Max($p[1], $p[2]))) - ([math]::Min($p[0], [math]::Min($p[1], $p[2])))
            $tot++
            if ($l -ge 60 -and $l -le 175 -and $s -lt 45) { $dim++ }
        }
    }
    return [math]::Round($dim / $tot, 3)
}

function Test-RedPx { param($P) return ($P[0] -gt 170 -and $P[1] -lt 100 -and $P[2] -lt 110 -and ($P[0] - $P[1]) -gt 90) }

function Find-ShellConfirmDialog {
    param($Buf)
    $W = $Buf.W; $H = $Buf.H; $GX = 200; $GY = 120
    $x0 = [int]($W * 0.25); $x1 = [int]($W * 0.78); $y0 = [int]($H * 0.25); $y1 = [int]($H * 0.80)
    $grid = New-Object 'bool[,]' $GY, $GX
    for ($j = 0; $j -lt $GY; $j++) { for ($i = 0; $i -lt $GX; $i++) {
        $grid[$j, $i] = Test-RedPx (Get-Px $Buf ([int]($x0 + ($x1 - $x0) * $i / $GX)) ([int]($y0 + ($y1 - $y0) * $j / $GY))) } }
    $seen = New-Object 'bool[,]' $GY, $GX
    $cands = @()
    for ($j = 0; $j -lt $GY; $j++) { for ($i = 0; $i -lt $GX; $i++) {
        if (-not $grid[$j, $i] -or $seen[$j, $i]) { continue }
        $stack = New-Object System.Collections.Generic.Stack[int]
        $stack.Push($j * $GX + $i); $seen[$j, $i] = $true
        $minx = $i; $maxx = $i; $miny = $j; $maxy = $j; $cells = 0
        while ($stack.Count -gt 0) {
            $v = $stack.Pop(); $cy = [math]::Floor($v / $GX); $cx = $v % $GX; $cells++
            if ($cx -lt $minx) { $minx = $cx }; if ($cx -gt $maxx) { $maxx = $cx }; if ($cy -lt $miny) { $miny = $cy }; if ($cy -gt $maxy) { $maxy = $cy }
            foreach ($d in @(@(1, 0), @(-1, 0), @(0, 1), @(0, -1))) {
                $nx = $cx + $d[0]; $ny = $cy + $d[1]
                if ($nx -ge 0 -and $nx -lt $GX -and $ny -ge 0 -and $ny -lt $GY -and $grid[$ny, $nx] -and -not $seen[$ny, $nx]) { $seen[$ny, $nx] = $true; $stack.Push($ny * $GX + $nx) }
            }
        }
        $bx1 = [int]($x0 + ($x1 - $x0) * $minx / $GX); $bx2 = [int]($x0 + ($x1 - $x0) * ($maxx + 1) / $GX)
        $by1 = [int]($y0 + ($y1 - $y0) * $miny / $GY); $by2 = [int]($y0 + ($y1 - $y0) * ($maxy + 1) / $GY)
        $rw = $bx2 - $bx1; $rh = $by2 - $by1
        if ($rh -le 0) { continue }
        $fill = $cells / (($maxx - $minx + 1) * ($maxy - $miny + 1))
        if (-not (($rw / $W) -ge 0.05 -and ($rw / $W) -le 0.13 -and ($rw / $rh) -ge 1.8 -and ($rw / $rh) -le 4.2 -and $fill -gt 0.6)) { continue }
        $st = [math]::Max(1, [int]($W / 500)); $g = [int]($W * 0.01)
        $c = 0; $ok = 0
        for ($y = $by1 + [int]($rh / 4); $y -le $by2 - [int]($rh / 4); $y += $st) { for ($x = $bx2 + $g; $x -lt [math]::Min($W - 1, $bx2 + $g + $rw); $x += $st) {
            $p = Get-Px $Buf $x $y; $l = 0.299 * $p[0] + 0.587 * $p[1] + 0.114 * $p[2]
            $s = ([math]::Max($p[0], [math]::Max($p[1], $p[2]))) - ([math]::Min($p[0], [math]::Min($p[1], $p[2])))
            $c++; if ($l -ge 222 -and $l -le 249 -and $s -lt 18) { $ok++ } } }
        $pill = $ok / [math]::Max($c, 1)
        $c = 0; $ok = 0
        for ($y = [math]::Max(0, $by1 - [int]($rh * 3.5)); $y -lt [math]::Max(0, $by1 - [int]($rh * 1.5)); $y += $st) { for ($x = [math]::Max(0, $bx1 - $rw); $x -lt [math]::Min($W - 1, $bx2 + $rw); $x += $st) {
            $p = Get-Px $Buf $x $y; $l = 0.299 * $p[0] + 0.587 * $p[1] + 0.114 * $p[2]
            $c++; if ($l -ge 245) { $ok++ } } }
        $body = $ok / [math]::Max($c, 1)
        $cands += [pscustomobject]@{ RelX = [math]::Round($bx1 / $W, 3); RelY = [math]::Round($by1 / $H, 3); RelW = [math]::Round($rw / $W, 3); Aspect = [math]::Round($rw / $rh, 2); Fill = [math]::Round($fill, 2); CancelPill = [math]::Round($pill, 2); WhiteBody = [math]::Round($body, 2); Match = ($pill -ge 0.6 -and $body -ge 0.7) }
    } }
    return $cands
}

function Measure-VisualBitmap {
    param([System.Drawing.Bitmap]$Bitmap, [string]$Source)
    $buf = Get-PixelBuffer -Bitmap $Bitmap
    $dim = Measure-DimOverlay -Buf $buf
    $cands = @(Find-ShellConfirmDialog -Buf $buf)
    return [pscustomobject]@{ Available = $true; Reason = ''; Source = $Source; Width = $buf.W; Height = $buf.H
        DimFraction = $dim; OverlayLikely = ($dim -ge 0.10); ShellDialogLikely = (@($cands | Where-Object { $_.Match }).Count -gt 0); ShellCandidates = $cands }
}

function Measure-VisualFile {
    param([string]$Path)
    $bmp = New-Object System.Drawing.Bitmap($Path)
    try { return (Measure-VisualBitmap -Bitmap $bmp -Source (Split-Path -Leaf $Path)) } finally { $bmp.Dispose() }
}

# Live: copy the Vyapar window's screen area. Only meaningful when Vyapar is in front (checked by caller).
function Measure-VisualWindow {
    param([int]$X, [int]$Y, [int]$W, [int]$H)
    if ($W -lt 200 -or $H -lt 200) { return [pscustomobject]@{ Available = $false; Reason = 'window too small' } }
    $bmp = New-Object System.Drawing.Bitmap($W, $H)
    $g = [System.Drawing.Graphics]::FromImage($bmp)
    try {
        $g.CopyFromScreen($X, $Y, 0, 0, (New-Object System.Drawing.Size($W, $H)))
        return (Measure-VisualBitmap -Bitmap $bmp -Source 'live window capture (in memory, not saved)')
    } finally { $g.Dispose(); $bmp.Dispose() }
}
