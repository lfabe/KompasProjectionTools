"""Offline validation. The standard library suffices for a normal x64 build."""
from argparse import ArgumentParser
from contextlib import closing
from pathlib import Path
import re
import sqlite3
import struct
from xml.etree import ElementTree
from zipfile import ZipFile

ROOT = Path(__file__).resolve().parents[1]
IDS = {1, 101, 102, 103}
LEGACY = (b"KsCP-",b"ProjectionWithCenters.rtw")
PAYLOAD = {
    "KptProjection.xml", "KptProjection.rtw", "KptProjection_ru-RU.db",
    "Images_ru-RU/centers.png", "Help/pages.db", "Help/KptProjection_ru-RU.zip",
    *(f"KPTProjection-{part}.otf" for part in ("Mono","Base","Accent")),
}


def check(ok, reason):
    if not ok:
        raise RuntimeError(reason)


def database(file, query):
    with closing(sqlite3.connect(file.resolve().as_uri() + "?mode=ro",uri=True)) as db:
        check(db.execute("pragma integrity_check").fetchone() == ("ok",),file.name)
        return db.execute(query).fetchall()


def verify_help(folder):
    tips = database(folder/"KptProjection_ru-RU.db",
                    "SELECT Ids.Id, Help.Image, Help.D1, Help.D2, Help.D3 FROM Ids JOIN Help ON Ids.Name=Help.Id")
    pages = database(folder/"Help/pages.db", "SELECT Id, Page FROM Page")
    check(len(pages)==len(tips)==4,"duplicate or missing help record")
    check({row[0] for row in pages} == {row[0] for row in tips} == IDS, "help IDs")
    with ZipFile(folder/"Help/KptProjection_ru-RU.zip") as z:
        check(z.testzip() is None,"invalid help zip")
        check(set(z.namelist())=={*(name for _,name in pages),"index.html","centers.png"},"help filenames")
        for i,page in pages:
            html = z.read(page).decode("utf-8")
            img, *paragraphs = next(row[1:] for row in tips if row[0]==i)
            check(all(p and p in html for p in paragraphs),"tip and help differ")
            if i in (1,103):
                check(img == "Images_ru-RU/centers.png" and (folder/img).read_bytes() ==
                      z.read("centers.png") == (ROOT/"docs/ui-v2/tooltip.png").read_bytes(),"tooltip picture")
            if i==103:
                check("вспомогательн" in html and "перемещении" in html,"dependency explanation")


def verify_fonts(folder, outlines=False):
    for layer in ("Base","Accent","Mono"):
        file = folder/f"KPTProjection-{layer}.otf"
        source = ROOT/("resources" if layer=="Mono" else "docs/ui-v2")/file.name
        data = file.read_bytes()
        check(data.startswith(b"OTTO") and data==source.read_bytes(),"package font "+layer)
        family = "KPT Projection "+layer
        check(family.encode("utf-16-be") in data,"font family "+layer)
        if outlines:
            from fontTools.ttLib import TTFont
            from fontTools.pens.boundsPen import BoundsPen
            with TTFont(file,checkChecksums=2) as font:
                chars = font.getBestCmap()
                expected = {0xE101,0xE103}
                if layer=="Mono":
                    expected |= {0xE111,0xE112}
                check(set(chars)==expected and font["name"].getDebugName(1)==family, "wrong glyphs")
                glyphs = font.getGlyphSet()
                for name in chars.values():
                    pen = BoundsPen(glyphs)
                    glyphs[name].draw(pen)
                    x0,y0,x1,y1 = pen.bounds
                    check(256<=x0<x1<=2304 and -256<=y0<y1<=1792,"symbol bounds "+name)
                    check(font["hmtx"][name][0]==2560,"glyph width "+name)


def verify_binary(file):
    data = file.read_bytes()
    pe, = struct.unpack_from("<I",data,0x3c)
    signature, arch = struct.unpack_from("<4sH",data,pe)
    check(data[:2]==b"MZ" and signature==b"PE\0\0" and arch==0x8664,"expected x64 binary")
    check(all(key+b"\0" in data for key in (b"LoadKompasLibrary",b"UnloadKompasLibrary")), "RTW exports")
    check(not any(n in data for n in LEGACY),"old RTW dependency")
    if file.parent.parent.name=="Release":
        check(b"intentional QA failure" not in data,"fault injection in release")


def verify(folder, outlines=False):
    files = {p.relative_to(folder).as_posix() for p in folder.rglob("*") if p.is_file()}
    check(files == PAYLOAD,"unexpected package contents: "+str(files ^ PAYLOAD))
    app = ElementTree.parse(folder/"KptProjection.xml").getroot()
    check(app.tag=="application" and app.get("id")==app.get("libName")=="KptProjection","library identity")
    command, = app.findall("appCommand")
    check(command.get("id")=="1" and command.get("appIcon")=="E101" and
          command.get("title")=="Спроецировать с центрами","entry metadata")
    check(len(app.findall("toolBarSet"))==1 and
          len(app.findall(".//toolBar/appCommand"))==1 and
          len(app.findall("toolBarSet[@id='REGIME_SKETCH_TOOLS']/toolBar/appCommand[@id='1']"))==1,
          "one command in the sketch ribbon")
    check(len(app.findall("menu/appItem[@id='1']"))==1,"one menu alias")
    check(app.get("iconFont")=="#KPT Projection Base" and
          app.get("iconAccentFont")=="#KPT Projection Accent","theme resources")
    verify_binary(folder/"KptProjection.rtw")
    verify_help(folder)
    verify_fonts(folder,outlines)


def check_interaction():
    source = "\n".join(p.read_text(encoding="utf-8") for p in (ROOT/"src").iterdir()
                       if p.suffix in (".cpp",".hpp",".h"))
    for required in ("CreatePropertyManager(false)", "ShowTabs()", "ksControlMultiButton",
                     "GetLibraryName()", "GetIconsFont()",
                     "ExecuteKompasCommand(", "AddCreateObjectHandler(", "AddClosePaintHandler(",
                     "AddClosePaintGlHandler(", "GetCurve2D()", "AddChangeThemeHandler("):
        check(required in source,"missing SDK path: "+required)
    for forbidden in ("SetTimer","SendInput","GetSelectionManager(","GetLibProcess(",
                      "CreateProcessParam(","ICirclePtr","ClearUndo(","AddProjectionOf(",
                      "SetEnableUndo(","DeleteWrongProjection(","SetReadOnly("):
        check(forbidden not in source,"forbidden SDK path: "+forbidden)
    check(not re.search(r'GetUniqueId\(\)\s*[!=]=\s*L"KptProjection"',source),
          "v24 library identity must be checked by library name")
    source = (ROOT/"src/Kompas.hpp").read_text(encoding="utf-8")
    check(re.findall(r"\{Mode::\w+, 0x([0-9A-F]+), L",source)==["E111","E112","E103"],"button order")


if __name__=="__main__":
    args = ArgumentParser()
    args.add_argument("package", type=Path)
    args.add_argument("--fonts",action="store_true",help="inspect glyph outlines with fontTools")
    options = args.parse_args()
    verify(options.package.resolve(strict=True),options.fonts)
    check_interaction()
    print("Package checks passed", "with font outlines" if options.fonts else "")
