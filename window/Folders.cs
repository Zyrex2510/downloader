// Where everything lives on the PC: %LOCALAPPDATA%\Downloader.
using System;
using System.IO;

static class Folders
{
    public static readonly string Root = Path.Combine(LocalAppData(), "Downloader");
    public static readonly string Data = Path.Combine(Root, "data");
    public static readonly string WebView = Path.Combine(Root, "webview");
    public static readonly string Apps = Path.Combine(Root, "app");
    public static readonly string App = Path.Combine(Apps, Payload.BuildId);

    static string LocalAppData()
    {
        string folder = Environment.GetEnvironmentVariable("LOCALAPPDATA");
        return string.IsNullOrEmpty(folder)
            ? Environment.GetFolderPath(Environment.SpecialFolder.LocalApplicationData)
            : folder;
    }
}
