using System;
using System.Collections.Generic;
using System.Linq;
using System.IO;

namespace Kpt
{
    internal static class SetupTests
    {
        private sealed class Catalog : ICatalog
        {
            internal sealed class Entry : IEntry
            {
                private readonly Catalog owner;
                internal bool RejectDelete;
                public string Id { get; set; }
                public int RuntimeId { get; set; }
                public string Folder { get; set; }
                public string PathName { get; set; }
                public bool Attached { get; set; }
                public int AutoStart { get; set; }
                public bool Delete() { return !RejectDelete && owner.All.Remove(this); }
                public Entry(Catalog source,string path) {
                    owner=source; PathName=path; Id=Registration.Id; Folder=Registration.Folder;
                }
            }
            internal readonly List<Entry> All = new List<Entry>();
            internal string Reject;
            public IEnumerable<IEntry> Entries() { return All; }
            public IEntry Add(string path)
            {
                if (path == Reject) throw new InvalidOperationException("failed loading");
                var entry = new Entry(this,path);
                All.Add(entry);
                return entry;
            }
        }

        private static void Check(bool condition)
        {
            if (!condition) throw new Exception("Setup check failed");
        }
        private static void Refused(Action action)
        {
            try { action(); }
            catch (InvalidOperationException) { return; }
            throw new Exception("Unexpectedly permitted");
        }
        public static int Main()
        {
            const string path = @"D:\QA\one\KptProjection.rtw";
            const string next = @"D:\QA\two\KptProjection.rtw";
            var catalog = new Catalog();
            var thirdParty = (Catalog.Entry)catalog.Add(@"D:\Other\Tool.rtw");
            thirdParty.Id="unrelated";
            thirdParty.Attached=true;
            var first = new Registration(catalog,path);
            var second = new Registration(catalog,next);
            first.Install(null);
            first.Install(null);
            Check(catalog.All.Count==2 && first.Find(false).Attached && first.Find(false).AutoStart==1);
            var original=(Catalog.Entry)first.Find(false);
            original.RuntimeId=-124;
            var mirror=(Catalog.Entry)catalog.Add(path);
            mirror.Folder="";
            mirror.RuntimeId=-124;
            mirror.Attached=true;
            Check(first.Find(false)==original);
            first.Install(null);
            Check(mirror.Delete() && catalog.All.Count==2);
            mirror=(Catalog.Entry)catalog.Add(path);
            mirror.RuntimeId=-124;
            mirror.Attached=true;
            Refused(first.Uninstall);
            mirror.Folder="";
            mirror.RuntimeId=555;
            Refused(() => first.Install(null));
            mirror.RuntimeId=-124;
            mirror.PathName=next;
            Refused(first.Uninstall);
            mirror.PathName=path;
            mirror.Attached=false;
            Refused(first.Uninstall);
            Check(mirror.Delete());
            Refused(() => second.Install(null));
            Refused(second.Uninstall);
            Refused(() => second.Install(@"D:\wrong-path.rtw"));
            catalog.Reject=next;
            Refused(() => second.Install(path));
            Check(first.Find(false).PathName == path && first.Find(false).Attached && first.Find(false).AutoStart==1);
            catalog.Reject=null;
            second.Install(path);
            Check(second.Find(false).PathName==next && catalog.All.Count==2);
            var installed=(Catalog.Entry)second.Find(false);
            installed.RejectDelete=true;
            Refused(second.Uninstall);
            Check(installed.Attached && installed.AutoStart==1);
            installed.RejectDelete=false;
            second.Uninstall();
            second.Uninstall();
            Check(catalog.All.Single()==thirdParty && thirdParty.Attached && thirdParty.AutoStart==0);
            var legacy=(Catalog.Entry)catalog.Add(@"D:\Other\ProjectionWithCenters.rtw");
            legacy.Id="legacy";
            legacy.Attached=true;
            Refused(() => first.Install(null));
            Check(legacy.Attached && catalog.All.Count==2);
            string test = Path.Combine(Directory.GetCurrentDirectory(),"test-"+Guid.NewGuid().ToString("N"));
            Directory.CreateDirectory(test);
            var map = new HelpMap(test,Path.GetDirectoryName(path));
            map.Apply(true);
            map.Apply(true);
            Check(Directory.GetFiles(test).Length==1);
            Refused(() => new HelpMap(test,Path.GetDirectoryName(next)).Apply(false));
            map.Apply(false);
            map.Apply(false);
            Directory.Delete(test);
            Console.WriteLine("SetupTests passed");
            return 0;
        }
    }
}
