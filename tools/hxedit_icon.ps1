# hxedit_icon.ps1 - draw the patched copy's icon on Windows: HX Edit's own icon (from HX Edit.exe) with a band reading
# LABEL, written as a .ico. Run by tools/hxedit_patch.py (brand_win) and by the setup page's Windows installer:
#   powershell -NoProfile -ExecutionPolicy Bypass -File hxedit_icon.ps1 <HX Edit.exe> <out.ico> <label>
# Uses only Windows' own System.Drawing; the picture comes from the user's own HX Edit. The Mac's counterpart is
# tools/hxedit_icon.js (same band: 80 % wide, 25 % high, 9 % above the bottom edge, orange, white bold label).
param(
    [Parameter(Mandatory = $true)][string]$Exe,
    [Parameter(Mandatory = $true)][string]$Out,
    [string]$Label = 'bass'
)
$ErrorActionPreference = 'Stop'
Add-Type -AssemblyName System.Drawing
Add-Type -Namespace HXtra -Name IconNative -MemberDefinition @'
[DllImport("user32.dll", CharSet = CharSet.Unicode)]
public static extern uint PrivateExtractIcons(string file, int index, int cx, int cy, IntPtr[] icons, uint[] ids,
                                              uint count, uint flags);
[DllImport("user32.dll")]
public static extern bool DestroyIcon(IntPtr icon);
'@

# HX Edit's first icon, as large as it has it (up to 256 px)
$handles = New-Object IntPtr[] 1
$ids = New-Object uint32[] 1
$got = [HXtra.IconNative]::PrivateExtractIcons($Exe, 0, 256, 256, $handles, $ids, 1, 0)
if ($got -eq 0 -or $got -eq [uint32]::MaxValue -or $handles[0] -eq [IntPtr]::Zero) { throw "no icon in $Exe" }
$base = [System.Drawing.Icon]::FromHandle($handles[0]).ToBitmap()
[void][HXtra.IconNative]::DestroyIcon($handles[0])

$images = New-Object System.Collections.Generic.List[object]
foreach ($w in 256, 64, 48, 32, 24, 16) {
    $bmp = New-Object System.Drawing.Bitmap $w, $w, ([System.Drawing.Imaging.PixelFormat]::Format32bppArgb)
    $g = [System.Drawing.Graphics]::FromImage($bmp)
    $g.SmoothingMode = [System.Drawing.Drawing2D.SmoothingMode]::AntiAlias
    $g.InterpolationMode = [System.Drawing.Drawing2D.InterpolationMode]::HighQualityBicubic
    $g.TextRenderingHint = [System.Drawing.Text.TextRenderingHint]::AntiAliasGridFit
    $g.DrawImage($base, 0, 0, $w, $w)
    $bw = $w * 0.80; $bh = $w * 0.25; $bx = ($w - $bw) / 2; $by = $w - $w * 0.09 - $bh
    $d = 2 * $bh * 0.22
    $path = New-Object System.Drawing.Drawing2D.GraphicsPath
    $path.AddArc($bx, $by, $d, $d, 180, 90)
    $path.AddArc($bx + $bw - $d, $by, $d, $d, 270, 90)
    $path.AddArc($bx + $bw - $d, $by + $bh - $d, $d, $d, 0, 90)
    $path.AddArc($bx, $by + $bh - $d, $d, $d, 90, 90)
    $path.CloseFigure()
    $brush = New-Object System.Drawing.SolidBrush ([System.Drawing.Color]::FromArgb(255, 232, 84, 26))
    $g.FillPath($brush, $path)
    $font = New-Object System.Drawing.Font 'Segoe UI', ([single]($bh * 0.72)), ([System.Drawing.FontStyle]::Bold),
                                           ([System.Drawing.GraphicsUnit]::Pixel)
    $fmt = New-Object System.Drawing.StringFormat
    $fmt.Alignment = [System.Drawing.StringAlignment]::Center
    $fmt.LineAlignment = [System.Drawing.StringAlignment]::Center
    $rect = New-Object System.Drawing.RectangleF ([single]$bx), ([single]$by), ([single]$bw), ([single]$bh)
    $g.DrawString($Label, $font, [System.Drawing.Brushes]::White, $rect, $fmt)
    $g.Dispose(); $brush.Dispose(); $font.Dispose(); $path.Dispose()
    $ms = New-Object System.IO.MemoryStream
    $bmp.Save($ms, [System.Drawing.Imaging.ImageFormat]::Png)
    $bmp.Dispose()
    $images.Add(@($w, $ms.ToArray()))
}
$base.Dispose()

# .ico with PNG images (Windows Vista and later read those at every size)
$fs = [System.IO.File]::Create($Out)
$wr = New-Object System.IO.BinaryWriter $fs
$wr.Write([uint16]0); $wr.Write([uint16]1); $wr.Write([uint16]$images.Count)
$offset = 6 + 16 * $images.Count
foreach ($img in $images) {
    $size = if ($img[0] -ge 256) { 0 } else { $img[0] }
    $data = [byte[]]$img[1]
    $wr.Write([byte]$size); $wr.Write([byte]$size); $wr.Write([byte]0); $wr.Write([byte]0)
    $wr.Write([uint16]1); $wr.Write([uint16]32); $wr.Write([uint32]$data.Length); $wr.Write([uint32]$offset)
    $offset += $data.Length
}
foreach ($img in $images) { $wr.Write([byte[]]$img[1]) }
$wr.Close()
