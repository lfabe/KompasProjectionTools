"""Compile the original UI symbols into local CFF fonts. No system installation."""

from pathlib import Path
from xml.etree import ElementTree

from fontTools.fontBuilder import FontBuilder
from fontTools.pens.boundsPen import BoundsPen
from fontTools.pens.t2CharStringPen import T2CharStringPen
from fontTools.pens.transformPen import TransformPen
from fontTools.svgLib.path import parse_path
from fontTools.ttLib import TTFont


ROOT = Path(__file__).resolve().parent
SYMBOLS = {0xE101: "command", 0xE103: "centers"}
LAYERS = {"Mono": ("base", "accent"), "Base": ("base",), "Accent": ("accent",)}
EM, ADVANCE, ASCENT, DESCENT = 2048, 2560, 1946, -512
GRID = (128, 0, 0, -128, 256, 1792)


def outlines(name, layers):
    paths = ElementTree.parse(ROOT / f"{name}.svg").findall("{*}path")
    by_id = {path.attrib["id"]: path.attrib["d"] for path in paths}
    if set(by_id) != {"base", "accent"} or len(paths) != 2:
        raise ValueError(f"Expected two paths in {name}.svg")
    pen = T2CharStringPen(ADVANCE, None)
    for layer in layers:
        parse_path(by_id[layer], TransformPen(pen, GRID))
    return pen.getCharString()


def build(style, layers):
    family = f"KPT Projection {style}"
    postscript = family.replace(" ", "") + "-Regular"
    builder = FontBuilder(EM, isTTF=False)
    builder.font.recalcTimestamp = False
    builder.font["head"].created = builder.font["head"].modified = 3800000000
    chars = {".notdef": T2CharStringPen(ADVANCE, None).getCharString()}
    chars.update({name: outlines(name, layers) for name in SYMBOLS.values()})
    builder.setupGlyphOrder(list(chars))
    builder.setupCharacterMap(SYMBOLS)
    builder.setupCFF(postscript, {"FullName": family, "FamilyName": family,
                                  "Weight": "Regular", "version": "1.0"}, chars, {})
    metrics = {}
    for name, char in chars.items():
        bounds = char.calcBounds(None)
        metrics[name] = (ADVANCE, round(bounds[0]) if bounds else 0)
    builder.setupHorizontalMetrics(metrics)
    builder.setupHorizontalHeader(ascent=ASCENT, descent=DESCENT, lineGap=0)
    builder.setupNameTable({
        "familyName": family, "styleName": "Regular", "fullName": family,
        "psName": postscript, "uniqueFontIdentifier": postscript + "-1.0",
        "version": "Version 1.000",
    })
    builder.setupOS2(sTypoAscender=ASCENT, sTypoDescender=DESCENT, sTypoLineGap=0,
                     usWinAscent=ASCENT, usWinDescent=-DESCENT, fsType=0)
    builder.setupPost()
    builder.setupMaxp()
    path = ROOT / f"KPTProjection-{style}.otf"
    builder.save(path)
    with TTFont(path, checkChecksums=2) as font:
        assert font.getBestCmap() == SYMBOLS
        assert font["name"].getDebugName(1) == family
        glyphs = font.getGlyphSet()
        for name in SYMBOLS.values():
            pen = BoundsPen(glyphs)
            glyphs[name].draw(pen)
            x0, y0, x1, y1 = pen.bounds
            assert 256 <= x0 < x1 <= 2304 and -256 <= y0 < y1 <= 1792
            assert font["hmtx"][name] == (ADVANCE, round(x0))
    print(f"{path.name}: {family} / U+E101, U+E103")


if __name__ == "__main__":
    for variant, parts in LAYERS.items():
        build(variant, parts)
