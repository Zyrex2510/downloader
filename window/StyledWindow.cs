// What all our windows share: the icon, the colours of the page, and being sharp on every screen.
using System;
using System.Drawing;
using System.Windows.Forms;

abstract class StyledWindow : Form
{
    Look look;

    /// The scaling of the screen this window is on: 96 is 100%, 144 is 150%.
    protected int Dpi { get; private set; }

    protected StyledWindow(Look look, Rectangle where)
    {
        this.look = look;
        Dpi = Native.DpiAt(where);
        AutoScaleMode = AutoScaleMode.None;
        BackColor = look.Ground;
        StartPosition = FormStartPosition.Manual;
        Text = "Downloader";
    }

    protected Look Look
    {
        get { return look; }
        set
        {
            look = value;
            BackColor = look.Ground;
            look.ApplyTo(Handle);
        }
    }

    /// Brings the window to the front, wherever it was. False if it was already closed.
    public virtual bool Reveal()
    {
        if (IsDisposed)
            return false;
        Show();
        if (WindowState == FormWindowState.Minimized)
            Native.ShowWindow(Handle, Native.SW_RESTORE);  // unlike WindowState, this remembers a maximised window
        Activate();
        Native.SetForegroundWindow(Handle);
        return true;
    }

    protected int Scaled(int atFullSize)
    {
        return atFullSize * Dpi / 96;
    }

    /// The size of the whole window around a page of this size at 100% scaling.
    protected Size WindowSize(Size page)
    {
        return new Size(Scaled(page.Width), Scaled(page.Height)) + Frame;
    }

    protected Size Frame
    {
        get { return Native.FrameSize(CreateParams.Style, CreateParams.ExStyle, Dpi); }
    }

    /// Moved to a screen with another scaling.
    protected virtual void OnScalingChanged() { }

    protected override void OnHandleCreated(EventArgs e)
    {
        base.OnHandleCreated(e);
        look.ApplyTo(Handle);
    }

    protected override void OnLoad(EventArgs e)
    {
        base.OnLoad(e);
        Native.SetIcons(Handle, Dpi);  // not earlier: a Form gives itself a default icon once it is created
    }

    protected override void WndProc(ref Message m)
    {
        if (m.Msg == Native.WM_DPICHANGED)
        {
            Dpi = (int)m.WParam & 0xFFFF;
            OnScalingChanged();
            Native.MoveTo(Handle, m.LParam);
            Native.SetIcons(Handle, Dpi);
            return;
        }
        base.WndProc(ref m);
    }

    /// Moves a rectangle so that it is completely inside the other one, and shrinks it if it has to.
    protected static Rectangle Inside(Rectangle room, Rectangle window)
    {
        window.Width = Math.Min(window.Width, room.Width);
        window.Height = Math.Min(window.Height, room.Height);
        window.X = Math.Max(room.Left, Math.Min(window.X, room.Right - window.Width));
        window.Y = Math.Max(room.Top, Math.Min(window.Y, room.Bottom - window.Height));
        return window;
    }

    protected static Rectangle Centred(Rectangle around, Size size)
    {
        return new Rectangle(around.X + (around.Width - size.Width) / 2, around.Y + (around.Height - size.Height) / 2, size.Width, size.Height);
    }
}
