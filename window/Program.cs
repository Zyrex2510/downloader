// Downloader.exe: shows the program in a real window. Everything it needs is inside this one file.
// build\build.py puts it together with the C# 5 compiler that is part of Windows.
using System;
using System.IO;
using System.Reflection;
using System.Runtime.Versioning;
using System.Threading;
using System.Windows.Forms;

[assembly: AssemblyTitle("Downloader")]  // what Windows calls the program, for example in the Task Manager
[assembly: AssemblyProduct("Downloader")]
[assembly: AssemblyDescription("Saves YouTube and Instagram videos, or only their music")]
[assembly: AssemblyCompany("Zyrex")]
[assembly: AssemblyCopyright("© 2026 Zyrex")]
[assembly: AssemblyVersion("2.0.0.0")]
[assembly: TargetFramework(".NETFramework,Version=v4.6.2")]

static class Program
{
    /// Start the exe with this to unpack everything again, in case a file was damaged or removed.
    public const string Repair = "--repair";

    [STAThread]
    static int Main(string[] arguments)
    {
        Application.EnableVisualStyles();
        Application.SetCompatibleTextRenderingDefault(false);
        if (!Environment.Is64BitProcess)
            return Fail(Words.Now.Needs64Bit);

        // Whatever nobody has expected: say it, write it down, and end.
        Application.ThreadException += (sender, e) => Environment.Exit(Fail(e.Exception));
        AppDomain.CurrentDomain.UnhandledException += (sender, e) => Environment.Exit(Fail((Exception)e.ExceptionObject));
        AppDomain.CurrentDomain.AssemblyResolve += FindLibrary;
        SynchronizationContext.SetSynchronizationContext(new WindowsFormsSynchronizationContext());
        using (var instance = new SingleInstance())
        {
            if (instance.Claim())
                Application.Run(new Session(instance, Array.IndexOf(arguments, Repair) >= 0));
        }
        return 0;
    }

    /// The WebView2 libraries are not next to this exe but in the unpacked program.
    static Assembly FindLibrary(object sender, ResolveEventArgs e)
    {
        string file = Path.Combine(Folders.App, "window", new AssemblyName(e.Name).Name + ".dll");
        return File.Exists(file) ? Assembly.LoadFrom(file) : null;
    }

    static int Fail(Exception error)
    {
        ErrorLog.Write(error);
        return Fail(Words.Now.HasToClose + "\n\n" + error.Message);
    }

    static int Fail(string message)
    {
        MessageBox.Show(message, "Downloader", MessageBoxButtons.OK, MessageBoxIcon.Warning);
        return 1;
    }
}
