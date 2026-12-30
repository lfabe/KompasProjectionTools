"""Build v24 offline help and extended tips from the same Russian text."""
from contextlib import closing
from html import escape
from pathlib import Path
from shutil import copyfile
import sqlite3
import sys
from zipfile import ZipFile, ZipInfo, ZIP_DEFLATED

TITLE = "Спроецировать с центрами"
SECTIONS = {
    1: (TITLE,
        "Команда работает при редактировании эскиза детали или сборки.",
        "Выберите проекцию, пересечение с плоскостью эскиза или центры круглых рёбер.",
        "Esc завершает команду. Ранее построенные объекты остаются в эскизе."),
    101: ("Спроецировать объект",
          "Укажите вершину, ребро или грань для проецирования.",
          "КОМПАС сразу создаст проекцию и сохранит связь с моделью.",
          "Чтобы получить только положения отверстий, выберите третий режим."),
    102: ("Объекты пересечения",
          "Укажите объекты, пересекающие плоскость эскиза, в модели или в дереве.",
          "Повторное указание убирает объект из списка. Проверьте предварительный результат и стили.",
          "Нажмите «Создать объект». Для нового пересечения укажите следующий набор."),
    103: ("Спроецировать центры окружностей",
          "Укажите круглое ребро или грань. Точки центров связываются с отверстиями через вспомогательные окружности.",
          "При перемещении отверстий точки переместятся вместе с ними. Существующая проекция сохраняет свой стиль.",
          "Дуги, прямые и окружности, которые проецируются в эллипс или отрезок, пропускаются."),
}

DETAILS = {
    1: ("Начните с первой кнопки для обычной проекции. Если нужны центры отверстий, "
        "нажмите третью кнопку и укажите грань. Для четырёх отверстий появятся четыре "
        "точки центров. Прямые рёбра грани останутся за пределами эскиза.",),
    102: ("Список, стили и подтверждение находятся на штатной вкладке «Параметры». "
          "Чтобы перейти к центрам, откройте вкладку плагина слева и нажмите третью кнопку. "
          "Смена режима сбрасывает неподтверждённый набор.",),
    103: ("При повторном выборе того же отверстия вторая точка не появится. "
          "Если открыто дерево, первым щелчком в графической области верните параметры. "
          "Затем укажите ребро или грань ещё раз.",
          "Сохраняйте вспомогательную окружность, пока нужна связь. Удаление исходного "
          "отверстия может оставить точку в прежнем положении. "
          "Проверьте зависимые построения перед сохранением.",
          "Если между отменой и повтором КОМПАС автоматически сохранил модель, "
          "связь с отверстием может потеряться. При предупреждении сразу нажмите Ctrl+Z "
          "и укажите источник заново. После выхода из команды проверка прекращается.",
          "После ошибки построения в истории может остаться пустой шаг. "
          "Перед следующей отменой проверьте эскиз."),
}


def sqlite_file(file, init):
    # Replace only the generated files. Never open a user database for writing.
    temp = file.with_suffix(".building")
    if temp.exists():
        temp.unlink()
    with closing(sqlite3.connect(temp)) as db:
        with db:
            init(db)
        if db.execute("PRAGMA integrity_check").fetchone()[0] != "ok":
            raise ValueError(f"Invalid database {temp}")
    temp.replace(file)


def tips(db):
    db.executescript("""
        CREATE TABLE Help(Id TEXT, Image TEXT, D1 TEXT, D2 TEXT, D3 TEXT);
        CREATE TABLE Ids(Id INTEGER, Name TEXT);
        CREATE INDEX ids_name_index ON Ids(Name);
        CREATE INDEX ids_id_index ON Ids(Id);
        CREATE INDEX help_id_index ON Help(Id);
    """)
    for key, (_, *text) in SECTIONS.items():
        name = f"KPT_{key}"
        image = "Images_ru-RU/centers.png" if key in (1, 103) else ""
        db.execute("INSERT INTO Help VALUES (?,?,?,?,?)", (name, image, *text))
        db.execute("INSERT INTO Ids VALUES (?,?)", (key, name))


def pages(db):
    db.execute("CREATE TABLE Page(Id INTEGER, Page TEXT)")
    db.execute("CREATE INDEX page_id_index ON Page(Id)")
    db.executemany("INSERT INTO Page VALUES (?,?)", [(i, f"KPT_{i}.html") for i in SECTIONS])


def page(key):
    title, *paragraphs = SECTIONS[key]
    html = f"""<!doctype html>
<html lang="ru"><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>{escape(title)}</title>
<style>
:root{{color-scheme:light dark}}body{{margin:2em auto;padding:0 1.5em;max-width:46em;
font:16px/1.55 "Segoe UI",sans-serif}}h1{{font-size:1.5em}}nav{{border-top:1px solid #8895a0;padding:1em 0}}
a{{display:block;margin:.45em 0;color:#176b9a}}img{{max-width:100%;height:auto}}figure{{margin:1.5rem 0}}
figcaption{{font-size:.88em}}@media(prefers-color-scheme:dark){{a{{color:#82d2fa}}}}
</style><main><h1>{escape(title)}</h1>"""
    html += "".join(f"<p>{escape(p)}</p>" for p in paragraphs)
    if key in (1, 103):
        html += """<figure><img src="centers.png" width="320" height="156" alt="Грань с тремя отверстиями и точки их центров">
<figcaption>На схеме показаны центры. В эскизе вспомогательные окружности сохраняют связь точек с моделью.</figcaption></figure>"""
    html += "".join(f"<p>{escape(p)}</p>" for p in DETAILS.get(key, ()))
    html += '<nav aria-label="Другие режимы">'
    html += "".join(f'<a href="KPT_{i}.html">{escape(t[0])}</a>' for i,t in SECTIONS.items() if i != key)
    return (html + "</nav></main></html>").encode("utf-8")


def build(package):
    root = Path(__file__).resolve().parents[1]
    if package.name != "KptProjection" or not (package / "KptProjection.xml").is_file():
        raise ValueError("Expected a built KptProjection directory")
    images = package / "Images_ru-RU"
    help_dir = package / "Help"
    images.mkdir(exist_ok=True)
    help_dir.mkdir(exist_ok=True)
    png = images / "centers.png"
    copyfile(root / "docs/ui-v2/tooltip.png", png)
    sqlite_file(package / "KptProjection_ru-RU.db", tips)
    sqlite_file(help_dir / "pages.db", pages)
    files = {"index.html":page(1),"centers.png":png.read_bytes()}
    files.update({f"KPT_{i}.html":page(i) for i in SECTIONS})
    with ZipFile(help_dir / "KptProjection_ru-RU.zip", "w") as z:
        for name, content in files.items():
            z.writestr(ZipInfo(name), content, compress_type=ZIP_DEFLATED)


if __name__ == "__main__":
    build(Path(sys.argv[1]).resolve())
