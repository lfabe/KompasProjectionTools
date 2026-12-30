#Requires -Version 7.0
# Draw a proof from the compiled fonts without a window or a display device.
using namespace System.Drawing
using namespace System.Drawing.Drawing2D
[CmdletBinding()]
param([string]$Package = (Join-Path $PSScriptRoot '..\out\Release\KptProjection'))

Set-StrictMode -Version Latest
$ErrorActionPreference = 'Stop'
Add-Type -AssemblyName System.Drawing.Common, PresentationCore, WindowsBase
$types=@{}
$brushes=@{}
foreach ($variant in 'Mono','Base','Accent') {
    $file = Get-Item -LiteralPath (Join-Path $Package "KPTProjection-$variant.otf")
    $types[$variant] = [System.Windows.Media.GlyphTypeface]::new([uri]$file.FullName)
}
$strong = 'Segoe UI Semibold'

function Get-Ink($hex) {
    if (!$brushes.ContainsKey($hex)) {
        $brushes[$hex] = [SolidBrush]::new([ColorTranslator]::FromHtml($hex))
    }
    $brushes[$hex]
}

function Add-Box($x,$y,$width,$height,$ink) {
    $dc.FillRectangle((Get-Ink $ink),[int]$x,[int]$y,$width,$height)
}

function Add-Word($x,$y,$message,$size,$ink,$face='Segoe UI') {
    $font = [Font]::new($face,[single]$size,[FontStyle]::Regular,[GraphicsUnit]::Pixel)
    try {
        $dc.DrawString($message,$font,(Get-Ink $ink),[single]$x,[single]$y)
    } finally { $font.Dispose() }
}

function Add-Symbol($x,$y,$id,$ink,$size=16,$variant='Mono') {
    $font = $types[$variant]
    $index = $font.CharacterToGlyphMap[$id]
    if (!$index) { throw "Missing glyph $variant $id" }
    $shape = $font.GetGlyphOutline($index,$size,$size)
    $flat = $shape.GetFlattenedPathGeometry(0.02,[System.Windows.Media.ToleranceType]::Absolute)
    $ox = $x-$size/8
    $oy = $y+7*$size/8
    $outline = [GraphicsPath]::new([FillMode]::Winding)
    try {
        foreach ($figure in $flat.Figures) {
            $vertices = [Collections.Generic.List[PointF]]::new()
            $vertices.Add([PointF]::new(($ox+$figure.StartPoint.X),($oy+$figure.StartPoint.Y)))
            foreach ($segment in $figure.Segments) {
                if ($segment -is [System.Windows.Media.LineSegment]) {
                    $vertices.Add([PointF]::new(($ox+$segment.Point.X),($oy+$segment.Point.Y)))
                } else {
                    foreach ($pt in $segment.Points) {
                        $vertices.Add([PointF]::new(($ox+$pt.X),($oy+$pt.Y)))
                    }
                }
            }
            if ($vertices.Count -gt 2) { $outline.AddPolygon($vertices.ToArray()) }
        }
        if (!$outline.PointCount) { throw "Empty glyph $variant $id" }
        $dc.FillPath((Get-Ink $ink),$outline)
    } finally { $outline.Dispose() }
}

function Write-Plate($name,$width,$height,[scriptblock]$paint) {
    $bitmap = [Bitmap]::new($width,$height,[Imaging.PixelFormat]::Format32bppArgb)
    $dc = [Graphics]::FromImage($bitmap)
    try {
        $dc.SmoothingMode = [SmoothingMode]::AntiAlias
        $dc.PixelOffsetMode = [PixelOffsetMode]::Half
        $dc.TextRenderingHint = [Text.TextRenderingHint]::AntiAliasGridFit
        & $paint
        $dc.Flush()
        $bitmap.Save((Join-Path $PSScriptRoot "..\docs\ui-v2\$name"),[Imaging.ImageFormat]::Png)
    } finally {
        $dc.Dispose()
        $bitmap.Dispose()
        foreach ($brush in $brushes.Values) { $brush.Dispose() }
    }
}
Write-Plate 'packaged-icons.png' 1016 334 {
    foreach ($col in 0,1) {
        $x = 508*$col
        $bg,$fg,$accent,$active,$hint = if ($col) {
            '#474747','#E1E1E1','#54D7EF','#171717','#C0C0C0'
        } else {
            '#F1F1F1','#333333','#0084B0','#343434','#62686B'
        }
        Add-Box $x 0 508 334 $bg
        Add-Word ($x+24) 18 @('Светлая тема','Тёмная тема')[$col] 16 $fg $strong
        $marks = @(0xe101,0xe111,0xe112,0xe103)
        $labels = @('Запуск команды','Проекция','Пересечение','Центры')
        $sizes = @(16,20,24,32)
        foreach ($j in 0..3) {
            Add-Word ($x+188+$j*54) 22 ([string]$sizes[$j]) 12 $hint
        }
        foreach ($row in 0..3) {
            $cy = 76 + 58*$row
            $cp = $marks[$row]
            Add-Word ($x+24) ($cy-10) $labels[$row] 14 $fg
            foreach ($j in 0..3) {
                $sz = $sizes[$j]
                Add-Symbol ($x+195+54*$j-$sz/2) ($cy-$sz/2) $cp $fg $sz
            }
            if ($row -eq 0 -or $row -eq 3) {
                Add-Symbol ($x+421) ($cy-20) $cp $fg 40 'Base'
                Add-Symbol ($x+421) ($cy-20) $cp $accent 40 'Accent'
            } else {
                Add-Symbol ($x+421) ($cy-20) $cp $fg 40
            }
        }
        Add-Word ($x+24) 286 'Выбор режима' 14 $fg
        foreach ($mode in 1..3) {
            $sx = $x+172+($mode-1)*102
            Add-Box $sx 280 91 32 $bg
            foreach ($j in 1..3) {
                $left = $sx+3+($j-1)*29
                $ink = $fg
                if ($j -eq $mode) {
                    Add-Box $left 283 26 26 $active
                    $ink = '#FFFFFF'
                }
                Add-Symbol ($left+5) 288 $marks[$j] $ink
            }
        }
    }
}
