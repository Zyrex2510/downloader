// The program's page. This view shows that page and nothing else, and carries messages between it and the window.
using System;
using System.Drawing;
using System.Threading.Tasks;
using System.Windows.Forms;
using Microsoft.Web.WebView2.Core;
using Microsoft.Web.WebView2.WinForms;

sealed class PageView : WebView2
{
    const int MostCrashes = 3;

    readonly TaskCompletionSource<bool> loaded = new TaskCompletionSource<bool>();
    string home;
    ulong visit;
    int crashes;

    public event Action<JsonObject> Received = delegate { };

    /// Raised when the page cannot be shown any more.
    public event Action Broken = delegate { };

    public PageView(Color background)
    {
        Dock = DockStyle.Fill;
        SetBackground(background);
    }

    /// Completes when the page has been read and its scripts have run.
    public Task Loaded
    {
        get { return loaded.Task; }
    }

    public void SetBackground(Color colour)
    {
        BackColor = colour;
        DefaultBackgroundColor = colour;
    }

    /// Fails if WebView2 does not work on this PC.
    public async Task Prepare()
    {
        await EnsureCoreWebView2Async(await WebViews.CreateEnvironment());
        WebViews.LockDown(CoreWebView2);
        CoreWebView2.FrameNavigationStarting += (sender, e) => e.Cancel = true;
        CoreWebView2.NavigationStarting += StayHome;
        CoreWebView2.NavigationCompleted += CheckVisit;
        CoreWebView2.DOMContentLoaded += Greet;
        CoreWebView2.PermissionRequested += AllowPasting;
        CoreWebView2.ProcessFailed += Recover;
        CoreWebView2.WebMessageReceived += PassOn;
    }

    /// The address looks like http://127.0.0.1:51234/?key=...
    public void Open(string address)
    {
        home = new Uri(address).GetLeftPart(UriPartial.Authority) + "/";
        CoreWebView2.Navigate(address);
    }

    public void Post(object message)
    {
        if (!IsDisposed && CoreWebView2 != null)
            CoreWebView2.PostWebMessageAsJson(JsonObject.Write(message));
    }

    bool IsOwn(string address)
    {
        return home != null && address.StartsWith(home, StringComparison.Ordinal);
    }

    void StayHome(object sender, CoreWebView2NavigationStartingEventArgs e)
    {
        if (IsOwn(e.Uri))
        {
            visit = e.NavigationId;
            return;
        }
        e.Cancel = true;
        Browser.Open(e.Uri);
    }

    void CheckVisit(object sender, CoreWebView2NavigationCompletedEventArgs e)
    {
        if (e.NavigationId == visit && !e.IsSuccess && e.WebErrorStatus != CoreWebView2WebErrorStatus.OperationCanceled)
            Broken();
    }

    void Greet(object sender, CoreWebView2DOMContentLoadedEventArgs e)
    {
        Post(new { type = "host", version = GetType().Assembly.GetName().Version.ToString(2) });
        loaded.TrySetResult(true);
    }

    void AllowPasting(object sender, CoreWebView2PermissionRequestedEventArgs e)
    {
        if (e.PermissionKind == CoreWebView2PermissionKind.ClipboardRead && IsOwn(e.Uri))
            e.State = CoreWebView2PermissionState.Allow;
        e.SavesInProfile = false;  // the address is different at every start
    }

    void Recover(object sender, CoreWebView2ProcessFailedEventArgs e)
    {
        if (e.ProcessFailedKind == CoreWebView2ProcessFailedKind.RenderProcessExited && ++crashes <= MostCrashes)
            Reload();
        else if (e.ProcessFailedKind == CoreWebView2ProcessFailedKind.RenderProcessExited
            || e.ProcessFailedKind == CoreWebView2ProcessFailedKind.BrowserProcessExited)
            Broken();
    }

    void PassOn(object sender, CoreWebView2WebMessageReceivedEventArgs e)
    {
        if (!IsOwn(e.Source))
            return;
        var message = new JsonObject(e.WebMessageAsJson);
        // Later, not inside this event: WebView2 does not allow dialogs in its events, or closing the window.
        BeginInvoke(new Action(() => Received(message)));
    }
}
