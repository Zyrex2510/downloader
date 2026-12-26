// The real window. The page fills it, and this class does what a page cannot do by itself.
using System;
using System.Collections.Generic;
using System.Drawing;
using System.Net;
using System.Threading.Tasks;
using System.Windows.Forms;
using Microsoft.Web.WebView2.Core;

sealed class MainWindow : StyledWindow
{
    static readonly Size SmallestPage = new Size(760, 560);  // at 100% scaling, like WindowMemory.Page
    static readonly TimeSpan TimeToAnswer = TimeSpan.FromSeconds(5);
    static readonly TimeSpan TimeToTidy = TimeSpan.FromSeconds(0.5);
    static readonly TimeSpan TimeToNotify = TimeSpan.FromSeconds(3);
    static readonly TimeSpan TimeToRead = TimeSpan.FromSeconds(12);

    readonly WindowMemory memory;
    readonly LocalProgram program;
    readonly PageView page;
    readonly Notifier notifier;
    readonly Timer background = new Timer { Interval = 500 };
    readonly TaskCompletionSource<bool> finished = new TaskCompletionSource<bool>(), broken = new TaskCompletionSource<bool>();

    int busy;             // downloads that are running, as the page says
    bool leaving;         // close without asking
    DateTime askedAt;     // when the page was last asked what to do with running downloads
    DateTime leaveAt;     // when to end by itself, once nothing is running
    bool pickingFolder;
    string progressState = "none";
    double progressPercent;
    SignInWindow signIn;

    public MainWindow(WindowMemory memory, LocalProgram program)
        : base(memory.Look, WantedScreen(memory).Bounds)
    {
        this.memory = memory;
        this.program = program;
        page = new PageView(memory.Look.Ground);
        page.Received += Obey;
        page.Broken += delegate { broken.TrySetResult(true); };
        Controls.Add(page);
        ActiveControl = page;
        Place(WantedScreen(memory));

        notifier = new Notifier(Dpi);
        notifier.Clicked += OnNotificationClicked;
        notifier.Faded += delegate { leaveAt = DateTime.UtcNow; };
        background.Tick += LeaveWhenDone;
    }

    public PageView Page
    {
        get { return page; }
    }

    public Task Finished
    {
        get { return finished.Task; }
    }

    /// Completes when the page stopped working and only a new start helps.
    public Task Broken
    {
        get { return broken.Task; }
    }

    /// Shows the program's page. Fails if WebView2 does not work on this PC.
    public async Task Open()
    {
        await page.Prepare();
        string address = await program.Address;
        if (address == null)
            broken.TrySetResult(true);
        else
            page.Open(address);
    }

    public override bool Reveal()
    {
        if (!base.Reveal())
            return false;
        background.Stop();
        notifier.Stays = false;
        return true;
    }

    // --- Place and size ---

    static Screen WantedScreen(WindowMemory memory)
    {
        return memory.Corner == null
            ? Screen.FromPoint(Cursor.Position)
            : Screen.FromRectangle(new Rectangle(memory.Corner.Value, memory.Page));
    }

    /// Opens where the window was last time, but always completely on a screen.
    void Place(Screen screen)
    {
        int border = Frame.Width / 2;  // the side borders of a window are invisible and may be outside
        Rectangle room = Rectangle.FromLTRB(
            screen.WorkingArea.Left - border, screen.WorkingArea.Top, screen.WorkingArea.Right + border, screen.WorkingArea.Bottom + border);
        Size size = WindowSize(memory.Page);
        Rectangle wanted = memory.Corner == null ? Centred(room, size) : new Rectangle(memory.Corner.Value, size);
        MinimumSize = SmallestSize(room.Size);
        Bounds = Inside(room, wanted);
        if (memory.Maximised)
            WindowState = FormWindowState.Maximized;
    }

    Size SmallestSize(Size room)
    {
        Size smallest = WindowSize(SmallestPage);
        return new Size(Math.Min(smallest.Width, room.Width), Math.Min(smallest.Height, room.Height));
    }

    protected override void OnScalingChanged()
    {
        MinimumSize = SmallestSize(Screen.FromHandle(Handle).WorkingArea.Size);
    }

    void Remember()
    {
        Rectangle normal = WindowState == FormWindowState.Normal ? Bounds : RestoreBounds;
        Size page = normal.Size - Frame;
        memory.Corner = normal.Location;
        memory.Page = new Size((int)Math.Round(page.Width * 96.0 / Dpi), (int)Math.Round(page.Height * 96.0 / Dpi));
        memory.Maximised = WindowState == FormWindowState.Maximized;
        memory.Look = Look;
        memory.Save();
    }

    // --- Closing ---

    protected override void OnFormClosing(FormClosingEventArgs e)
    {
        base.OnFormClosing(e);
        bool asked = DateTime.UtcNow - askedAt < TimeToAnswer;
        if (e.CloseReason == CloseReason.UserClosing && page.Loaded.IsCompleted && !leaving && !asked)
        {
            // The page answers with a "close" message. Closing again means: now.
            e.Cancel = true;
            askedAt = DateTime.UtcNow;
            page.Post(new { type = "closing" });
            if (busy > 0)
                Reveal();  // because the page asks the person what to do
            else
                LeaveSoon(TimeToTidy);  // it only has to tell the program what was cancelled a moment ago
            return;
        }
        Remember();
    }

    protected override void OnFormClosed(FormClosedEventArgs e)
    {
        base.OnFormClosed(e);
        background.Dispose();
        notifier.Dispose();
        finished.TrySetResult(true);
    }

    void CloseNow()
    {
        leaving = true;
        Close();
    }

    void GoOnInBackground()
    {
        LeaveSoon(TimeToNotify);
        notifier.Stays = true;
        Hide();
    }

    void LeaveSoon(TimeSpan time)
    {
        leaveAt = DateTime.UtcNow + time;
        background.Start();
    }

    /// Ends the program once nothing is running and the last notification could be read.
    void LeaveWhenDone(object sender, EventArgs e)
    {
        DateTime now = DateTime.UtcNow;
        if (busy == 0 && now > leaveAt)
            CloseNow();
        else if (busy > 0 && leaveAt < now + TimeToNotify)
            leaveAt = now + TimeToNotify;
    }

    // --- What the page asks for ---

    protected override void WndProc(ref Message m)
    {
        base.WndProc(ref m);
        if (m.Msg == Taskbar.ButtonCreated)
            Taskbar.ShowProgress(Handle, progressState, progressPercent);
    }

    void Obey(JsonObject message)
    {
        switch (message.Text("type"))
        {
            case "look":
                ChangeLook(message);
                break;
            case "progress":
                progressState = message.Text("state");
                progressPercent = message.Number("value") ?? 0;
                Taskbar.ShowProgress(Handle, progressState, progressPercent);
                break;
            case "busy":
                busy = (int)(message.Number("count") ?? 0);
                break;
            case "pick-folder":
                PickFolder(message);
                break;
            case "notify":
                Notify(message);
                break;
            case "sign-in":
                SignIn(message);
                break;
            case "sign-out":
                SignOut();
                break;
            case "close":
                askedAt = DateTime.MinValue;
                background.Stop();
                if (message.Text("how") == "background")
                    GoOnInBackground();
                else if (message.Text("how") == "now")
                    CloseNow();
                break;
        }
    }

    void ChangeLook(JsonObject message)
    {
        Look = Look.From(message) ?? Look;
        page.SetBackground(Look.Ground);
        Remember();
    }

    void PickFolder(JsonObject message)
    {
        if (pickingFolder)
            return;
        pickingFolder = true;
        string folder = FolderDialog.Show(Handle, message.Text("title"), message.Text("start"));
        pickingFolder = false;
        page.Post(new { type = "folder", path = folder });
    }

    void Notify(JsonObject message)
    {
        string text = message.Text("text");
        if (Native.GetForegroundWindow() == Handle || string.IsNullOrEmpty(text))
            return;
        leaveAt = DateTime.UtcNow + TimeToRead;
        notifier.Show(message.Text("title"), text, message.Text("piece"));
    }

    void OnNotificationClicked(string piece)
    {
        Reveal();
        if (piece != null)
            page.Post(new { type = "notify-click", piece = piece });
    }

    // --- Signing in ---

    /// The profile of our web view keeps a sign-in, and the program is told about it at every start.
    public async Task PassOnSignIn()
    {
        List<CoreWebView2Cookie> cookies = await SignInWindow.FindSignIn(page.CoreWebView2);
        if (cookies.Count > 0)
            await SendCookies(cookies);
    }

    async void SignIn(JsonObject message)
    {
        if (signIn != null)
        {
            signIn.Activate();
            return;
        }
        var cookies = new List<CoreWebView2Cookie>();
        try
        {
            using (signIn = new SignInWindow(page.CoreWebView2, message.Text("title"), Look, Bounds))
                cookies = await signIn.Ask(this);
        }
        catch (Exception error)  // no reason to stop running downloads
        {
            ErrorLog.Write(error);
        }
        signIn = null;
        bool ok = cookies.Count > 0 && await SendCookies(cookies);
        page.Post(new { type = "signed-in", site = message.Text("site"), ok = ok });
    }

    async void SignOut()
    {
        page.CoreWebView2.CookieManager.DeleteAllCookies();
        await SendCookies(new List<CoreWebView2Cookie>());
    }

    async Task<bool> SendCookies(List<CoreWebView2Cookie> cookies)
    {
        try
        {
            await program.Send("api/sign-in", new { site = "instagram", cookies = cookies.ConvertAll(SignInWindow.Describe) });
            return true;
        }
        catch (WebException error)
        {
            ErrorLog.Write(error);
            return false;
        }
    }
}
