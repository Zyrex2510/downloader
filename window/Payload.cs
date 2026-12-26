// The program is packed inside this exe. The first start unpacks it to app\<build id>, later starts use it from there.
using System;
using System.ComponentModel;
using System.IO;
using System.IO.Compression;
using System.Linq;
using System.Reflection;
using System.Runtime.InteropServices;
using System.Security.Cryptography;
using System.Threading;
using System.Threading.Tasks;

static class Payload
{
    const string SmallFiles = "files";  // the one entry that is an archive itself, see build.py

    static readonly string[] About = ReadAbout();  // SHA-256 of the payload, size of everything in it
    static readonly string[] Essential = { @"runtime\pythonw.exe", @"program\app.py", @"window\Microsoft.Web.WebView2.WinForms.dll" };

    static long written;

    public static string BuildId
    {
        get { return About[0].Substring(0, 12); }
    }

    public static bool IsUnpacked
    {
        get { return Essential.All(file => File.Exists(Path.Combine(Folders.App, file))); }
    }

    /// From 0 to 1 while Unpack is running.
    public static double Progress
    {
        get { return Interlocked.Read(ref written) / double.Parse(About[1]); }
    }

    public static async Task Unpack(CancellationToken cancel)
    {
        string unfinished = Folders.App + ".tmp";
        Task<bool> checking = Task.Run(() => IsIntact());
        Task unpacking = UnpackTo(unfinished, cancel);
        await Task.WhenAny(unpacking);  // goes on after an error, unlike "await unpacking"
        bool intact = await checking;
        if (intact && unpacking.Status == TaskStatus.RanToCompletion)
        {
            await Task.Run(delegate { Rename(unfinished, Folders.App); });
            return;
        }
        await Task.Run(delegate { TryToRemove(unfinished); });
        if (!intact)
            throw new InvalidDataException(Words.Now.Damaged);  // the reason for whatever else went wrong
        await unpacking;  // throws its error
    }

    static async Task UnpackTo(string folder, CancellationToken cancel)
    {
        await Task.Run(delegate { Remove(folder); Remove(Folders.App); });
        await Task.WhenAll(
            Extract(OpenPayload, folder, cancel),
            Task.Run(async delegate
            {
                byte[] files = Decompress(ReadSmallFiles());
                await Extract(() => new MemoryStream(files), folder, cancel);
            }));
    }

    /// Deletes the programs of other versions.
    public static void RemoveOthers()
    {
        foreach (string folder in Directory.GetDirectories(Folders.Apps))
            if (!string.Equals(folder, Folders.App, StringComparison.OrdinalIgnoreCase))
                TryToRemove(folder);
    }

    /// Virus scanners look at every new file, so several files at a time are much faster than one by one.
    static Task Extract(Func<Stream> open, string folder, CancellationToken cancel)
    {
        int next = -1;
        return Task.WhenAll(Enumerable.Range(0, Math.Min(Environment.ProcessorCount, 8)).Select(worker => Task.Run(delegate
        {
            using (var archive = new ZipArchive(open()))
                for (int i; (i = Interlocked.Increment(ref next)) < archive.Entries.Count; )
                    if (archive.Entries[i].FullName != SmallFiles)
                        Extract(archive.Entries[i], folder, cancel);
        })));
    }

    static void Extract(ZipArchiveEntry entry, string folder, CancellationToken cancel)
    {
        string file = Path.Combine(folder, entry.FullName.Replace('/', '\\'));
        Directory.CreateDirectory(Path.GetDirectoryName(file));
        var buffer = new byte[1 << 17];
        using (Stream packed = entry.Open())
        using (var unpacked = new FileStream(file, FileMode.CreateNew, FileAccess.Write))
            for (int count; (count = packed.Read(buffer, 0, buffer.Length)) > 0; )
            {
                cancel.ThrowIfCancellationRequested();
                unpacked.Write(buffer, 0, count);
                Interlocked.Add(ref written, count);
            }
    }

    static byte[] ReadSmallFiles()
    {
        using (var archive = new ZipArchive(OpenPayload()))
        using (Stream packed = archive.GetEntry(SmallFiles).Open())
        using (var all = new MemoryStream())
        {
            packed.CopyTo(all);
            return all.ToArray();
        }
    }

    /// The build id is the start of the payload's SHA-256, which also reveals an incomplete download.
    static bool IsIntact()
    {
        using (var sha = new SHA256Cng())
        using (Stream payload = OpenPayload())
            return BitConverter.ToString(sha.ComputeHash(payload)).Replace("-", "").ToLowerInvariant() == About[0];
    }

    static string[] ReadAbout()
    {
        using (var reader = new StreamReader(Open("payload.txt")))
            return reader.ReadToEnd().Split(' ');
    }

    static Stream OpenPayload()
    {
        return Open("payload.zip");
    }

    static Stream Open(string resource)
    {
        return Assembly.GetExecutingAssembly().GetManifestResourceStream(resource);
    }

    /// Leaves a folder alone when something inside is still in use.
    static void TryToRemove(string folder)
    {
        try
        {
            Remove(folder);
        }
        catch (IOException) { }
        catch (UnauthorizedAccessException) { }
    }

    static void Remove(string folder)
    {
        if (!Directory.Exists(folder))
            return;
        // Renaming fails while a file inside is in use, so a running program is never half deleted.
        string old = folder + ".old";
        if (Directory.Exists(old))
            Directory.Delete(old, true);
        Rename(folder, old);
        Directory.Delete(old, true);
    }

    /// Virus scanners keep new files open for a moment, and until then their folder can't be renamed.
    static void Rename(string from, string to)
    {
        for (int attempt = 1; ; attempt++)
            try
            {
                Directory.Move(from, to);
                return;
            }
            catch (IOException)
            {
                if (attempt == 40)
                    throw;
                Thread.Sleep(250);
            }
    }

    // --- The compression built into Windows, which makes the small files a third smaller than .zip can ---

    const int LZMS = 5;

    static byte[] Decompress(byte[] packed)
    {
        IntPtr handle;
        if (!CreateDecompressor(LZMS, IntPtr.Zero, out handle))
            throw new Win32Exception();
        try
        {
            UIntPtr size;
            Decompress(handle, packed, (UIntPtr)packed.Length, null, UIntPtr.Zero, out size);  // only tells the size
            var unpacked = new byte[(int)size];
            if (!Decompress(handle, packed, (UIntPtr)packed.Length, unpacked, size, out size))
                throw new Win32Exception();
            return unpacked;
        }
        finally
        {
            CloseDecompressor(handle);
        }
    }

    [DllImport("cabinet.dll", SetLastError = true)]
    static extern bool CreateDecompressor(int algorithm, IntPtr memory, out IntPtr handle);

    [DllImport("cabinet.dll", SetLastError = true)]
    static extern bool Decompress(IntPtr handle, byte[] packed, UIntPtr packedSize, byte[] unpacked, UIntPtr unpackedSize, out UIntPtr size);

    [DllImport("cabinet.dll")]
    static extern bool CloseDecompressor(IntPtr handle);
}
