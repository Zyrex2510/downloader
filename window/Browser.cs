// Pages that do not belong in our window open in the person's own browser.
using System;
using System.ComponentModel;
using System.Diagnostics;
using System.IO;
using System.Linq;

static class Browser
{
    static readonly string[] CanShowApps = { @"Microsoft\Edge\Application\msedge.exe", @"Google\Chrome\Application\chrome.exe" };

    /// Opens a link from a page. Only https, because anything else could start other programs.
    public static void Open(string address)
    {
        Uri link;
        if (Uri.TryCreate(address, UriKind.Absolute, out link) && link.Scheme == Uri.UriSchemeHttps)
            Start(link.AbsoluteUri, "");
    }

    /// Shows the program's own page without tabs and address bar if Edge or Chrome is there, otherwise as a normal page.
    public static void OpenAsApp(string address)
    {
        string browser = (
            from program in CanShowApps
            from root in new[] { "ProgramFiles(x86)", "ProgramFiles", "LOCALAPPDATA" }
            let folder = Environment.GetEnvironmentVariable(root)
            where !string.IsNullOrEmpty(folder) && File.Exists(Path.Combine(folder, program))
            select Path.Combine(folder, program)).FirstOrDefault();
        if (browser == null || !Start(browser, "--app=" + address + " --window-size=1180,780"))
            Start(address, "");
    }

    static bool Start(string what, string arguments)
    {
        try
        {
            Process.Start(what, arguments);
            return true;
        }
        catch (Win32Exception)
        {
            return false;  // nothing on this PC opens it
        }
    }
}
