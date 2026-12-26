// The icon next to the clock. It carries Windows notifications, and stays there while the window is hidden.
using System;
using System.Windows.Forms;

sealed class Notifier : IDisposable
{
    const int Seconds = 10;

    readonly NotifyIcon icon;
    string piece;
    bool stays;

    /// Raised by a click, with the piece the notification was about or null for the icon itself.
    public event Action<string> Clicked = delegate { };

    /// Raised when the notification has disappeared by itself.
    public event Action Faded = delegate { };

    public Notifier(int dpi)
    {
        icon = new NotifyIcon { Icon = Native.SmallIcon(dpi), Text = "Downloader" };
        icon.MouseClick += delegate { Clicked(null); };
        icon.BalloonTipClicked += delegate { icon.Visible = stays; Clicked(piece); };
        icon.BalloonTipClosed += delegate { icon.Visible = stays; Faded(); };
    }

    public bool Stays
    {
        set { stays = icon.Visible = value; }
    }

    public void Show(string title, string text, string about)
    {
        piece = about;
        icon.Visible = true;
        icon.ShowBalloonTip(Seconds * 1000, title, text, ToolTipIcon.None);
    }

    public void Dispose()
    {
        icon.Dispose();
    }
}
