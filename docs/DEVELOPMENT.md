# Разработка KptProjection

[К установке и примерам](../README.md) · [Техническое задание](../Техническое%20задание%20v2.md)

## Сборка из исходников

Нужны PowerShell 7, Visual Studio 2022 с MSVC x64 и Windows SDK, .NET Framework с 64-разрядным csc.exe, Python 3.11+ в PATH. Нативный SDK должен содержать `SDK\KsAPI\Include\KsAPI.h` и `SDK\KsAPI\Lib64\ksAPI.lib`. По умолчанию используется `%ProgramFiles%\ASCON\KOMPAS-3D v24`. Для другой папки передайте `-Kompas 'D:\ASCON\KOMPAS-3D v24'`. Сборка использует готовые шрифты и стандартную библиотеку Python. Проект не скачивает зависимости.

Из корня исходников в PowerShell выполните

```powershell
pwsh -NoProfile -File .\build.ps1 -TestsOnly
pwsh -NoProfile -File .\build.ps1 -Configuration Debug
pwsh -NoProfile -File .\build.ps1 -Configuration Release
python.exe -B -X utf8 .\tools\pack.py
python.exe -B -X utf8 .\tests\clean.py
```

Код компилируется с `/W4 /WX`. Для совместимости с контейнерами STL в KsAPI даже Debug использует `/MD` и `_ITERATOR_DEBUG_LEVEL=0`. Каждый полный запуск проверяет нативные тесты, установщик, экспорты `LoadKompasLibrary` и `UnloadKompasLibrary`, единственность команды в XML и файлы комплекта. Манифест в исходниках хранится в UTF-8. В пакет записывается UTF-16LE с BOM.

Артефакты находятся в `out\<конфигурация>\KptProjection`, установщик рядом. Скрипт `tools\pack.py` проверяет содержимое и распакованный пакет, создаёт архивы для Windows и для разработчика, а также `dist\SHA256SUMS.txt`. Оба архива содержат контрольные суммы файлов. В архив исходников входят только проверенные модели из `tests/models`. Журналы из `docs/validation` остаются локальными. Перед добавлением новой модели проверьте метаданные автора и пути, затем обновите список в `.gitignore` и `tools/pack.py`.

## Проверки в КОМПАСе

Нужна установленная библиотека pywin32 в Python 3.11 x64. Запустите один тестовый экземпляр КОМПАС-3D v24, закройте все документы, отключите и исключите прежние регистрации KptProjection в этом профиле. Скрипты не запускают вторую программу, отказываются работать с посторонними документами и создают отдельные копии в `out\fixtures`. Не используйте редактор до завершения прогона.

```powershell
pwsh -NoProfile -File .\tests\build-sdk-suite.ps1
py -3.11 -B -X utf8 .\tests\kompas\suite.py
```

Полный прогон проверяет настоящие Debug и Release вне эскиза, вариант с удалением опоры, перестроение сохранённых файлов, 19 сценариев через отдельный стенд Release и три однократных отказа в Debug. Тестовые RTW собираются в собственные папки и исключаются из поставки. Протокол пишется в `out\fixtures\report-*\sdk.txt`. [Методика](experiments.md) поясняет отличие тестового вызова SDK от указания объекта в окне.

Дополнительный тест `py -3.11 -B -X utf8 .\tests\kompas\native.py --release grid-edges` строит центры по 240 отдельным рёбрам в одном эскизе. Стенд повторно указывает каждое ребро и грань целиком, затем открывает сохранённую деталь и сверяет координаты, связи и стили. [Результаты проверки П17](acceptance.md)

Для ручного прогона используйте `py -3.11 -B -X utf8 .\tests\kompas\live.py --release` в отдельном пустом экземпляре. Скрипт откроет копию Plate и временно подключит RTW. Войдите в эскиз вручную, выполните `run` в консоли стенда или вызовите команду кнопкой. `inspect` выводит состояние. После `detach` в этом же тестовом эскизе можно запустить `cycles.py --release`. Для завершения сначала выйдите из эскиза, затем выполните `close` в консоли. Только явная команда `save` сохраняет рабочую копию. [Ручные шаги](architecture-decisions/0001-independent-property-manager.md)

Для автоматической проверки команд в окне на пустом стенде выполните `py -3.11 -B -X utf8 .\tests\kompas\window.py`. Скрипт открывает видимые копии, вызывает команды КОМПАСа, проверяет сохранение двух эскизов, переходы между документами, работу после выхода и 50 циклов запуска. Для управления используется SDK. Он не воспроизводит щелчки по рёбрам и не проверяет внешний вид панели. [Подробности проверки в окне](../tests/kompas/GUI.md)

## Устройство и ресурсы

- [Entry.cpp](../src/Entry.cpp), [Context.cpp](../src/Context.cpp), [Session.cpp](../src/Session.cpp), [Events.cpp](../src/Events.cpp) — вход, определение контекста, переключение и время жизни подписок.
- [Panel.cpp](../src/Panel.cpp) и [ADR-0001](architecture-decisions/0001-independent-property-manager.md) — независимый менеджер свойств и штатные процессы КОМПАС.
- [Projection.hpp](../src/Projection.hpp), [Batch.hpp](../src/Batch.hpp), [Selection.cpp](../src/Selection.cpp), [Centers.cpp](../src/Centers.cpp) — отбор замкнутых окружностей, сопоставление источников, построение, проверка результата и откат.
- [Макет, эталон и исходные значки](ui-v2/README.md), [генератор шрифта панели](../resources/build_modes.py), [сборка справки](../resources/build_help.py). Шрифты остаются локальными. Для регенерации и дополнительной проверки нужен fontTools, проверена версия 4.39.2.

```powershell
py -3.11 -B .\docs\ui-v2\build_icons.py
py -3.11 -B .\resources\build_modes.py
pwsh -NoProfile -File .\build.ps1 -Configuration Release
py -3.11 -B .\tests\package.py .\out\Release\KptProjection --fonts
pwsh -NoProfile -STA -File .\tests\render-icons.ps1
py -3.11 -B .\tests\clean.py --fonts
```
