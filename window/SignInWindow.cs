// Instagram's own login page in a window of its own. The program never sees the password,
// only the cookies that Instagram gives a signed-in browser.
using System;
using System.Collections.Generic;
using System.Drawing;
using System.Threading.Tasks;
using System.Windows.Forms;
using Microsoft.Web.WebView2.Core;
using Microsoft.Web.WebView2.WinForms;

sealed class SignInWindow : StyledWindow
{
    const string Instagram = "https://www.instagram.com/";
    const string LoginPage = Instagram + "accounts/login/";
    const string SignInCookie = "sessionid";
    const int LookEvery = 700;  // ms
    static readonly Size PageSize = new Size(460, 720);

    readonly CoreWebView2 main;
    readonly WebView2 view = new WebView2 { Dock = DockStyle.Fill };
    readonly TaskCompletionSource<bool> closed = new TaskCompletionSource<bool>();

    /// Shares its profile, and with it the cookies, with the view of the main window.
    public SignInWindow(CoreWebView2 main, string title, Look look, Rectangle over)
        : base(look, over)
    {
        this.main = main;
        Text = title;
        MinimizeBox = false;
        ShowInTaskbar = false;
        view.DefaultBackgroundColor = look.Ground;
        Controls.Add(view);
        ActiveControl = view;
        Bounds = Inside(Screen.FromRectangle(over).WorkingArea, Centred(over, WindowSize(PageSize)));
    }

    /// Returns the cookies once the person has signed in, or an empty list if the window was closed before.
    public async Task<List<CoreWebView2Cookie>> Ask(IWin32Window owner)
    {
        var cookies = new List<CoreWebView2Cookie>();
        Show(owner);
        Task ready = view.EnsureCoreWebView2Async(main.Environment);
        if (await Task.WhenAny(ready, closed.Task) == closed.Task)
            return cookies;
        await ready;
        WebViews.LockDown(view.CoreWebView2);
        view.CoreWebView2.Settings.IsBuiltInErrorPageEnabled = true;  // unlike our own page, this one can be offline
        view.CoreWebView2.NavigationStarting += (sender, e) => e.Cancel = !e.Uri.StartsWith("https://", StringComparison.OrdinalIgnoreCase);
        // The real address is always visible, so that people know whose page asks for their password.
        string title = Text;
        view.CoreWebView2.SourceChanged += (sender, e) => Text = title + "  -  " + view.Source.GetLeftPart(UriPartial.Path);
        // An earlier sign-in, which Instagram may have ended since, would look like the new one. It comes back if there is no new one.
        List<CoreWebView2Cookie> earlier = (await FindSignIn(main)).FindAll(cookie => cookie.Name == SignInCookie);
        earlier.ForEach(main.CookieManager.DeleteCookie);
        view.CoreWebView2.Navigate(LoginPage);

        while (cookies.Count == 0 && await Task.WhenAny(closed.Task, Task.Delay(LookEvery)) != closed.Task)
            cookies = await FindSignIn(main);
        if (cookies.Count == 0)
            earlier.ForEach(main.CookieManager.AddOrUpdateCookie);
        return cookies;
    }

    /// The cookies of the person who is signed in, or an empty list.
    public static async Task<List<CoreWebView2Cookie>> FindSignIn(CoreWebView2 view)
    {
        List<CoreWebView2Cookie> cookies = await view.CookieManager.GetCookiesAsync(Instagram);
        bool signedIn = cookies.Exists(cookie => cookie.Name == SignInCookie && cookie.Value != "");
        return signedIn ? cookies : new List<CoreWebView2Cookie>();
    }

    /// A cookie the way the program expects it: "expires" is in seconds since 1970, or null if it ends with the session.
    public static object Describe(CoreWebView2Cookie cookie)
    {
        var start = new DateTime(1970, 1, 1, 0, 0, 0, DateTimeKind.Utc);
        return new
        {
            name = cookie.Name, value = cookie.Value, domain = cookie.Domain, path = cookie.Path,
            expires = cookie.IsSession ? (double?)null : (cookie.Expires.ToUniversalTime() - start).TotalSeconds,
            secure = cookie.IsSecure, httpOnly = cookie.IsHttpOnly,
        };
    }

    protected override void OnFormClosed(FormClosedEventArgs e)
    {
        base.OnFormClosed(e);
        closed.TrySetResult(true);
    }
}
