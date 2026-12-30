#Requires -Version 7.0
# Off-screen layout proof. All new symbols are drawn from the compiled fonts.
using namespace System.Windows
using namespace System.Windows.Media
using namespace System.Windows.Media.Imaging

Set-StrictMode -Version Latest
$ErrorActionPreference = 'Stop'
Add-Type -AssemblyName PresentationCore, WindowsBase
$types = @{}
foreach ($variant in 'Mono','Base','Accent') {
    $path = Join-Path $PSScriptRoot "KPTProjection-$variant.otf"
    $types[$variant] = [GlyphTypeface]::new([uri]$path)
}
$ui = [Typeface]::new('Segoe UI')
$strong = [Typeface]::new('Segoe UI Semibold')
$culture = [Globalization.CultureInfo]::GetCultureInfo('ru-RU')
$brushes = @{}

function Get-Ink($color) {
    if (-not $brushes.ContainsKey($color)) {
        $brushes[$color] = [SolidColorBrush]::new([ColorConverter]::ConvertFromString($color))
        $brushes[$color].Freeze()
    }
    $brushes[$color]
}

function Add-Box($x, $y, $width, $height, $ink) {
    $dc.DrawRectangle((Get-Ink $ink), $null, [Rect]::new($x,$y,$width,$height))
}

function Add-Word($x, $y, $message, $size, $ink, $face=$ui) {
    $t = [FormattedText]::new($message,$culture,[FlowDirection]::LeftToRight,
        $face,$size,(Get-Ink $ink),1.0)
    $dc.DrawText($t, [Point]::new($x,$y))
}

function Add-Shape($x, $y, $ink, $path, $stroke=0) {
    $dc.PushTransform([TranslateTransform]::new($x,$y))
    $geometry = [Geometry]::Parse($path)
    if ($stroke -eq 0) {
        $dc.DrawGeometry((Get-Ink $ink),$null,$geometry)
    } else {
        $dc.DrawGeometry($null,[Pen]::new((Get-Ink $ink),$stroke),$geometry)
    }
    $dc.Pop()
}

function Add-Symbol($x,$y,$id,$ink,$size=16,$variant='Mono') {
    $font = $types[$variant]
    $index = $font.CharacterToGlyphMap[$id]
    if (-not $index) { throw "Missing symbol $variant $id" }
    $shape = $font.GetGlyphOutline($index,$size,$size)
    $dc.PushTransform([TranslateTransform]::new(($x-$size/8),($y+7*$size/8)))
    $dc.DrawGeometry((Get-Ink $ink),$null,$shape)
    $dc.Pop()
}

function Add-Modes($selected,$normal,$active,$back) {
    # The first two marks are diagrams only. They are not shipped in the OTF.
    for ($i=1; $i -le 3; $i++) {
        $x = 8 + 29*($i-1)
        $ink = $normal
        if ($selected -eq $i) {
            Add-Box ($x-5) 45 26 26 $back
            $ink = $active
        }
        if ($i -eq 1) {
            Add-Shape $x 50 $ink 'M4,8 L16,8 12,16 0,16 Z M5,9 L11,12 13,9 Z'
            Add-Shape $x 50 $ink 'M4,3.5 L4,1.5 6,1.5 M7,1.5 H9 M10,1.5 H12 V3.5 M4,4.5 V6.5 H6 M7,6.5 H9 M10,6.5 H12 V4.5 M5.5,7 V9 M10.5,7 V9' 1
        } elseif ($i -eq 2) {
            Add-Shape $x 50 $ink 'M4.5,3 C4.5,0 11.5,0 11.5,3 C11.5,5.7 4.5,5.7 4.5,3 Z M4.5,3 V6 M11.5,3 V8 M4.5,8 V13 C4.5,15.5 11.5,15.5 11.5,13 V11 M4,4 L15.5,9 12,12 0.5,7 Z' 1
            Add-Shape $x 50 $ink 'M4,5 L13,9 11,11 2,7 Z M5,7 L10,9 11,8 6,6 Z'
        } else {
            Add-Symbol $x 50 0xe103 $ink
        }
    }
}

function Add-Panel($x,$y,$mode,$dark) {
    $dc.PushTransform([TranslateTransform]::new($x,$y))
    $caption,$body,$field,$outline,$fg,$active,$back,$blue = if ($dark) {
        '#333333','#474747','#656565','#B5B5B5','#D1D1D1','#FFFFFF','#000000','#32BAD9'
    } else {
        '#D9D9D9','#F1F1F1','#FFFFFF','#ADADAD','#393939','#FFFFFF','#343434','#0083D7'
    }
    $height = if ($mode -eq 2) { 347 } else { 144 }
    $bar = '#60CE8C'
    $ink = '#303937'
    $titles = @('','Спроецировать объект','Объекты пересечения','Спроецировать центры окружностей')
    $hints = @('','Укажите вершину, ребро или грань для проецирования',
        'Выберите объекты и нажмите "Создать объект" для пересечения с плоскостью',
        'Укажите круглое ребро или грань для проецирования центров')
    Add-Box -1 -1 480 ($height+2) '#292929'
    Add-Box 0 0 478 $height $body
    Add-Box 0 0 478 17 $caption
    Add-Word 3 0 'Параметры' 12 $fg
    Add-Word 462 -3 '⚙' 15 $fg ([Typeface]::new('Segoe UI Symbol'))
    Add-Box 0 17 478 1 '#222222'
    Add-Box 0 18 478 56 $bar
    Add-Box 0 74 478 1 '#222222'
    Add-Word 3 21 ('Эскиз > '+$titles[$mode]) 10.5 $ink
    $dc.DrawEllipse((Get-Ink $ink),$null,[Point]::new(436,30),8,8)
    Add-Word 433 21 '?' 13 $bar $strong
    Add-Shape 453 22 $ink 'M1.5,1 V15 M1,4.5 H5 M4.5,1.5 H8.5 V4.5 H4.5 Z M5.5,5 V13.5 H10 M6,8.5 H10 M9.5,7.5 H12.5 V9.5 H9.5 Z M9.5,12.5 H12.5 V14.5 H9.5 Z' 1
    Add-Modes $mode $ink $active $back
    Add-Shape 454 50 '#F05854' 'M1,1 L15,15 M15,1 L1,15' 2.4
    if ($mode -eq 2) {
        Add-Shape 427 50 '#259862' 'M1,7 L6,14 16,1' 2.6
        Add-Word 35 78 'Объекты:' 12 $fg
        Add-Box 87 86 347 102 $outline
        Add-Box 88 87 345 100 $field
        Add-Word 95 90 'Фронтальная плоскость' 12 $fg
        Add-Box 87 197 16 16 $outline
        Add-Box 88 198 14 14 $field
        Add-Word 106 197 'Продолжать до пересечения' 12 $fg
        foreach ($j in 0,1) {
            $sy = 227 + 28*$j
            Add-Box 87 $sy 347 24 $outline
            Add-Box 88 ($sy+1) 345 22 $field
            Add-Shape 418 ($sy+9) $fg 'M0,0 H10 L5,5 Z'
            if ($j -eq 0) {
                Add-Word 13 ($sy+3) 'Стиль линии:' 12 $fg
                Add-Box 91 ($sy+11) 80 2 $blue
                Add-Word 175 ($sy+3) 'Основная' 12 $fg
            } else {
                Add-Word 15 ($sy+3) 'Стиль точки:' 12 $fg
                Add-Shape 97 ($sy+7) '#E76575' 'M5,0 V10 M0,5 H10 M1.5,1.5 L8.5,8.5 M1.5,8.5 L8.5,1.5' 1.3
                Add-Word 114 ($sy+3) 'Вспомогательная точка' 12 $fg
            }
        }
    }
    $sy = if ($mode -eq 2) { $height-36 } else { $height-22 }
    Add-Box 0 $sy 478 1 '#272727'
    Add-Shape 4 ($sy+5) $fg 'M0,0 H13 V8 H11 V12 L7,8 H0 Z'
    Add-Word 20 ($sy+2) $hints[$mode] 12 $fg
    if ($mode -eq 2) { Add-Word 20 ($sy+16) 'эскиза' 12 $fg }
    Add-Shape 463 ($sy+5) $fg 'M0,0 L9,9 M9,0 L0,9' 1
    $dc.Pop()
}

function Write-Plate($name,$width,$height,[scriptblock]$paint) {
    $page = [DrawingVisual]::new()
    $dc = $page.RenderOpen()
    try { & $paint } finally { $dc.Close() }
    $target = [RenderTargetBitmap]::new($width,$height,96,96,[PixelFormats]::Pbgra32)
    $target.Render($page)
    $encoder = [PngBitmapEncoder]::new()
    $encoder.Frames.Add([BitmapFrame]::Create($target))
    $stream = [IO.File]::Create((Join-Path $PSScriptRoot $name))
    try { $encoder.Save($stream) } finally { $stream.Dispose() }
}

Write-Plate 'panel.png' 1016 731 {
    Add-Box 0 0 1016 731 '#E9EBED'
    foreach ($col in 0,1) {
        $x = 20 + $col*498
        Add-Word $x 10 @('Светлая тема','Тёмная тема')[$col] 16 '#2B3035' $strong
        Add-Panel $x 44 1 $col
        Add-Panel $x 204 2 $col
        Add-Panel $x 567 3 $col
    }
}

Write-Plate 'symbols.png' 1016 218 {
    foreach ($col in 0,1) {
        $x = 508*$col
        $bg,$fg,$accent = if ($col) {
            '#474747','#E1E1E1','#54D7EF'
        } else {
            '#F1F1F1','#333333','#0084B0'
        }
        Add-Box $x 0 508 218 $bg
        Add-Word ($x+24) 17 @('Светлая тема','Тёмная тема')[$col] 16 $fg $strong
        foreach ($row in 0,1) {
            $cy = 87 + 76*$row
            $cp = @(0xe101,0xe103)[$row]
            $text = @('Запуск команды','Проекция центров')[$row]
            Add-Word ($x+24) ($cy-9) $text 14 $fg
            $cx = $x+188
            foreach ($sz in 16,20,24,32) {
                Add-Symbol $cx ($cy-$sz/2) $cp $fg $sz
                $cx += 50
            }
            Add-Symbol ($x+414) ($cy-26) $cp $fg 52 'Base'
            Add-Symbol ($x+414) ($cy-26) $cp $accent 52 'Accent'
        }
    }
}

# Plane and source plate for the expanded help of mode 3.
Write-Plate 'tooltip.png' 320 156 {
    Add-Box 0 0 320 156 '#FFFFFF'
    foreach ($side in 0,1) {
        $dc.PushTransform([TranslateTransform]::new((11+180*$side),9))
        Add-Shape 0 0 '#00C6BD' 'M0,53 L91,0 118,15 27,68 Z' 1
        Add-Shape 0 66 '#A3E9CC' 'M0,53 L91,0 118,15 27,68 Z'
        Add-Shape 0 66 '#E0F7ED' 'M0,53 L27,68 118,15 118,22 27,75 0,60 Z'
        Add-Shape 0 66 '#1F282B' 'M0,53 L91,0 118,15 27,68 Z M0,53 V60 L27,75 118,22 V15 M27,68 V75' 1
        foreach ($pos in 0,1,2) {
            $cx = 30+29*$pos
            $cy = 51-17*$pos
            $dc.DrawEllipse((Get-Ink '#78B6A0'),[Pen]::new((Get-Ink '#1F282B'),1),
                [Point]::new($cx,($cy+66)),8,4.7)
            Add-Shape $cx ($cy+66) '#FFFFFF' 'M-6,2.5 Q0,-2 6,2.5 Q0,6 -6,2.5 Z'
            Add-Shape $cx ($cy+66) '#1F282B' 'M-6,2.5 Q0,-2 6,2.5' 0.9
            if ($side) {
                Add-Shape $cx $cy '#CF00B8' 'M-4,0 H4 M0,-4 V4 M-3,-3 L3,3 M-3,3 L3,-3' 1.3
            }
        }
        $dc.Pop()
    }
    Add-Shape 143 58 '#757575' 'M0,7 H17 V0 L34,15 17,30 V23 H0 Z'
}
