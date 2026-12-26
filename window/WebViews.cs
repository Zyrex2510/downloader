// What the page and the sign-in window have in common: one profile, and nothing that behaves like a browser.
using System.IO;
using System.Threading.Tasks;
using Microsoft.Web.WebView2.Core;

static class WebViews
{
    const int Oldest = 123;  // the first version that knows everything our page needs, from March 2024

    static WebViews()
    {
        CoreWebView2Environment.SetLoaderDllFolderPath(Path.Combine(Folders.App, "window", Native.RunsOnArm64() ? "arm64" : "x64"));
    }

    /// WebView2 is part of Windows 11 and of every Windows 10 with updates, but it can be missing or too old.
    public static bool CanShowOurPage
    {
        get
        {
            try
            {
                string version = CoreWebView2Environment.GetAvailableBrowserVersionString() ?? "";
                int major;
                return int.TryParse(version.Split('.')[0], out major) && major >= Oldest;
            }
            catch (WebView2RuntimeNotFoundException)
            {
                return false;
            }
        }
    }

    public static Task<CoreWebView2Environment> CreateEnvironment()
    {
        return CoreWebView2Environment.CreateAsync(null, Folders.WebView);
    }

    public static void LockDown(CoreWebView2 view)
    {
        CoreWebView2Settings settings = view.Settings;
        settings.AreBrowserAcceleratorKeysEnabled = false;  // printing, reloading, searching; copy and paste still work
        settings.AreDevToolsEnabled = false;
        settings.AreHostObjectsAllowed = false;
        settings.IsBuiltInErrorPageEnabled = false;
        settings.IsGeneralAutofillEnabled = false;
        settings.IsPasswordAutosaveEnabled = false;
        settings.IsPinchZoomEnabled = false;
        settings.IsStatusBarEnabled = false;
        settings.IsSwipeNavigationEnabled = false;
        settings.IsZoomControlEnabled = false;

        view.ContextMenuRequested += (sender, e) => e.Handled = !e.ContextMenuTarget.IsEditable;
        view.DownloadStarting += (sender, e) => e.Cancel = true;
        view.LaunchingExternalUriScheme += (sender, e) => e.Cancel = true;
        view.PermissionRequested += (sender, e) => e.State = CoreWebView2PermissionState.Deny;
        view.NewWindowRequested += (sender, e) =>
        {
            e.Handled = true;
            Browser.Open(e.Uri);
        };
    }
}
