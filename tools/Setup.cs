using System;
using System.Collections.Generic;
using System.Diagnostics;
using System.IO;
using System.Linq;
using System.Runtime.InteropServices;
using System.Text;
using System.Xml;

namespace Kpt
{
    internal interface IEntry
    {
        string Id { get; }
        int RuntimeId { get; }
        string Folder { get; }
        string PathName { get; }
        bool Attached { get; set; }
        int AutoStart { get; set; }
        bool Delete();
    }

    internal interface ICatalog
    {
        IEnumerable<IEntry> Entries();
        IEntry Add(string path);
    }

    // The only part dependent on KOMPAS. Use an existing instance, never create one.
    internal sealed class KompasCatalog : ICatalog
    {
        private readonly dynamic libraries;
        public KompasCatalog(bool write)
        {
            dynamic app = Marshal.GetActiveObject("KOMPAS.Application.7");
            string version = (string)app.ApplicationName[true];
            if (!version.Contains("v24"))
                throw new InvalidOperationException("Требуется КОМПАС-3D v24.");
            if (write && (int)app.Documents.Count != 0)
                throw new InvalidOperationException("Перед подключением или отключением закройте документы.");
            libraries = app.LibraryManager.ProceduresLibraries;
            Console.WriteLine(version);
        }

        internal sealed class Entry : IEntry
        {
            private readonly dynamic item;
            public Entry(object entry) { item = entry; }
            // The COM UniqueId is a transient integer. LibraryName is the
            // libName from the manifest (also verified against the full path).
            public string Id { get { return (string)item.LibraryName; } }
            public int RuntimeId { get { return (int)item.UniqueId; } }
            public string Folder { get { return (string)item.LibraryManagerFolder; } }
            public string PathName { get { return (string)item.PathName; } }
            public bool Attached
            {
                get { return (bool)item.Attach; }
                set { item.Attach = value; }
            }
            public int AutoStart
            {
                get { return (int)item.AutoStartStatus; }
                set { item.AutoStartStatus = value; }
            }
            public bool Delete() { return (bool)item.Delete(); }
        }

        public IEnumerable<IEntry> Entries()
        {
            int count = (int)libraries.Count;
            for (int i = 0; i < count; i++)
            {
                object lib = libraries.Item[i];
                if (lib == null) throw new InvalidOperationException("Не удалось прочитать список библиотек.");
                yield return new Entry(lib);
            }
        }

        public IEntry Add(string path)
        {
            object lib = libraries.Add(path, Registration.Folder);
            if (lib == null) throw new InvalidOperationException("КОМПАС не подключил библиотеку.");
            return new Entry(lib);
        }
    }

    internal sealed class Registration
    {
        public const string Id = "KptProjection";
        public const string Folder = "Инструменты эскиза";
        private readonly ICatalog catalog;
        private readonly string path;

        public Registration(ICatalog catalog, string path)
        {
            this.catalog = catalog;
            this.path = Path.GetFullPath(path);
        }
        private static bool Same(string a, string b)
        {
            return !String.IsNullOrEmpty(a) && !String.IsNullOrEmpty(b) &&
                String.Equals(Path.GetFullPath(a),Path.GetFullPath(b),StringComparison.OrdinalIgnoreCase);
        }
        private static bool Ours(IEntry item)
        {
            return String.Equals(item.Id,Id,StringComparison.OrdinalIgnoreCase);
        }
        private static bool Legacy(IEntry item)
        {
            string stem = Path.GetFileNameWithoutExtension(item.PathName) ?? "";
            return stem.Equals("ProjectionWithCenters",StringComparison.OrdinalIgnoreCase)
                || stem.StartsWith("KsCP-",StringComparison.OrdinalIgnoreCase)
                || stem.Equals("KsCP",StringComparison.OrdinalIgnoreCase);
        }
        public IEntry Find(bool installing)
        {
            var all = catalog.Entries().ToList();
            var matches = all.Where(Ours).ToList();
            // In v24 the active library can temporarily fill a second,
            // otherwise empty slot. Never remove that slot or identify a
            // logical instance by title alone. The real entry has a folder.
            if (matches.Count == 2)
            {
                var registered = matches.FirstOrDefault(e => e.Folder == Folder);
                var transient = matches.FirstOrDefault(e => String.IsNullOrEmpty(e.Folder));
                if (registered != null && transient != null && registered.Attached && transient.Attached &&
                    registered.RuntimeId != 0 && registered.RuntimeId == transient.RuntimeId &&
                    Same(registered.PathName, transient.PathName))
                    matches.Remove(transient);
            }
            if (matches.Count > 1)
                throw new InvalidOperationException("Найдено несколько KptProjection. Сверьте пути в Конфигураторе.");
            if (all.Any(e => Same(e.PathName,path) && !Ours(e)))
                throw new InvalidOperationException("Этот путь уже принадлежит другой библиотеке.");
            if (installing && all.Any(e => Legacy(e) && (e.Attached || e.AutoStart == 1)))
                throw new InvalidOperationException("Подключена старая команда. Сначала отключите её в Конфигураторе.");
            return matches.SingleOrDefault();
        }
        private static void Configure(IEntry item, int autoStart, bool attach)
        {
            if (item.AutoStart != autoStart) item.AutoStart = autoStart;
            if (item.Attached != attach) item.Attached = attach;
            if (item.AutoStart != autoStart || item.Attached != attach)
                throw new InvalidOperationException("КОМПАС не подтвердил состояние подключения.");
        }
        private void Remove(IEntry item, string expected)
        {
            if (!Ours(item) || !Same(item.PathName,expected))
                throw new InvalidOperationException("Путь или идентификатор не совпадает. Удаление отменено.");
            int autoStart = item.AutoStart;
            bool attach = item.Attached;
            try
            {
                Configure(item,0,false);
                if (!item.Delete()) throw new InvalidOperationException("КОМПАС не удалил запись библиотеки.");
            }
            catch
            {
                if (Ours(item) && Same(item.PathName,expected)) Configure(item,autoStart,attach);
                throw;
            }
        }
        public void Uninstall()
        {
            var old = Find(false);
            if (old == null) return;
            Remove(old,path);
            if (Find(false) != null) throw new InvalidOperationException("Запись библиотеки сохранилась.");
        }
        private void VerifyInstalled()
        {
            var actual = Find(false);
            if (actual == null || !Same(actual.PathName,path) || !actual.Attached || actual.AutoStart != 1)
                throw new InvalidOperationException("Не удалось подтвердить регистрацию.");
        }
        public void Install(string previous)
        {
            var old = Find(true);
            if (old != null && Same(old.PathName,path))
            {
                int autoStart = old.AutoStart;
                bool attached = old.Attached;
                try { Configure(old,1,true); VerifyInstalled(); }
                catch { Configure(old,autoStart,attached); throw; }
                return;
            }
            if (old == null && previous != null)
                throw new InvalidOperationException("Предыдущая регистрация не найдена.");
            int oldMode = 0;
            bool oldAttach = false;
            if (old != null)
            {
                if (!Same(old.PathName,previous))
                    throw new InvalidOperationException("Другая версия уже подключена. Укажите прежний путь при update.");
                oldMode = old.AutoStart;
                oldAttach = old.Attached;
                Remove(old,previous);
            }
            IEntry added = null;
            try
            {
                added = catalog.Add(path);
                if (!Ours(added) || !Same(added.PathName,path))
                    throw new InvalidOperationException("КОМПАС вернул другую библиотеку.");
                Configure(added,1,true);
                VerifyInstalled();
            }
            catch
            {
                if (added != null && Ours(added) && Same(added.PathName,path)) Remove(added,path);
                if (old != null && Find(false) == null)
                {
                    var restored = catalog.Add(previous);
                    if (!Ours(restored) || !Same(restored.PathName,previous))
                        throw new InvalidOperationException("Проверьте предыдущую версию в Конфигураторе.");
                    Configure(restored,oldMode,oldAttach);
                }
                throw;
            }
        }
    }

    internal sealed class HelpMap
    {
        private readonly string ini;
        private readonly string content;
        public HelpMap(string folder, string package)
        {
            ini = Path.Combine(folder,"KptProjection_v24_ru-RU.ini");
            string zip = Path.GetFullPath(Path.Combine(package,@"Help\KptProjection_ru-RU.zip"));
            content = "[Help]\r\npath=/KptProjection/24/ru-RU/\r\nroot=" + zip + "\r\n";
        }
        public void Apply(bool register)
        {
            if (File.Exists(ini))
            {
                if ((File.GetAttributes(ini) & FileAttributes.ReparsePoint) != 0 ||
                    !String.Equals(File.ReadAllText(ini),content,StringComparison.Ordinal))
                    throw new InvalidOperationException("По этому пути находится другая привязка справки. Файл сохранён.");
                if (!register) File.Delete(ini);
            }
            else if (register)
            {
                if (!Directory.Exists(Path.GetDirectoryName(ini)))
                    throw new InvalidOperationException("Каталог сервера справки АСКОН не найден.");
                using (var stream = new FileStream(ini,FileMode.CreateNew,FileAccess.Write,FileShare.None))
                using (var writer = new StreamWriter(stream,new UTF8Encoding(true)))
                    writer.Write(content);
            }
        }
    }

    internal static class Setup
    {
        private static void CheckPackage(string rtw)
        {
            string dir = Path.GetDirectoryName(rtw);
            if (!String.Equals(Path.GetFileName(rtw),"KptProjection.rtw",StringComparison.OrdinalIgnoreCase))
                throw new ArgumentException("Выберите файл KptProjection.rtw.");
            string[] files = { "KptProjection.rtw", "KptProjection.xml", "KPTProjection-Mono.otf",
                "KPTProjection-Base.otf","KPTProjection-Accent.otf", "KptProjection_ru-RU.db",
                @"Images_ru-RU\centers.png", @"Help\pages.db", @"Help\KptProjection_ru-RU.zip" };
            foreach (string file in files)
            {
                var info = new FileInfo(Path.Combine(dir,file));
                if (!info.Exists || info.Length == 0) throw new FileNotFoundException("Нет файла " + info.FullName);
            }
            var xml = new XmlDocument { XmlResolver = null };
            using (var reader = XmlReader.Create(Path.ChangeExtension(rtw,".xml"),
                    new XmlReaderSettings { DtdProcessing = DtdProcessing.Prohibit, XmlResolver = null }))
                xml.Load(reader);
            if (xml.SelectSingleNode("/application[@id='KptProjection'][@libName='KptProjection']/appCommand[@id='1']") == null ||
                xml.SelectNodes("/application/appCommand").Count != 1)
                throw new InvalidDataException("Манифест команды не прошёл проверку.");
            var ver = FileVersionInfo.GetVersionInfo(rtw);
            if (ver.ProductName != Registration.Id || String.IsNullOrEmpty(ver.FileVersion))
                throw new InvalidDataException("Некорректная версия RTW.");
            Console.WriteLine("{0}   {1}",ver.FileVersion,rtw);
        }
        [STAThread]
        public static int Main(string[] args)
        {
            Console.OutputEncoding = new UTF8Encoding(false);
            string cmd = args.Length == 0 ? "help" : args[0].ToLowerInvariant();
            if (!new[] {"install","uninstall","status","update","check","help-install","help-uninstall"}.Contains(cmd) ||
                    args.Length != (cmd == "update" ? 2 : 1))
            {
                Console.WriteLine("KptSetup.exe check | status | install | update <путь к прежнему KptProjection.rtw> | uninstall");
                Console.WriteLine("KptSetup.exe help-install | help-uninstall");
                return cmd == "help" ? 0 : 2;
            }
            try
            {
                string file = Path.Combine(AppDomain.CurrentDomain.BaseDirectory,@"KptProjection\KptProjection.rtw");
                if (cmd != "uninstall" && cmd != "status" && cmd != "help-uninstall") CheckPackage(file);
                if (cmd == "check") return 0;
                if (cmd == "help-install" || cmd == "help-uninstall")
                {
                    string folder = Environment.GetFolderPath(Environment.SpecialFolder.CommonApplicationData);
                    var map = new HelpMap(Path.Combine(folder,@"ASCON\HelpServer"),Path.GetDirectoryName(file));
                    map.Apply(cmd=="help-install");
                    Console.WriteLine(cmd=="help-install" ? "Локальная справка зарегистрирована." :
                                                         "Привязка локальной справки отсутствует.");
                    return 0;
                }
                string previous = null;
                if (cmd == "update")
                {
                    previous = Path.GetFullPath(args[1]);
                    CheckPackage(previous);
                }
                var registration = new Registration(new KompasCatalog(cmd != "status"),file);
                if (cmd == "install" || cmd == "update") registration.Install(previous);
                if (cmd == "uninstall") registration.Uninstall();
                var item = registration.Find(false);
                if (item == null) Console.WriteLine("KptProjection отсутствует в списке приложений.");
                else Console.WriteLine("KptProjection   {0}   подключён {1}   автозапуск {2}",
                    item.PathName,item.Attached,item.AutoStart);
                return 0;
            }
            catch (COMException e)
            {
                Console.Error.WriteLine("Проверьте, что запущен КОМПАС-3D v24. 0x{0:X8}  {1}", e.ErrorCode,e.Message);
                return 1;
            }
            catch (Exception e)
            {
                Console.Error.WriteLine(e.Message);
                return 1;
            }
        }
    }
}
