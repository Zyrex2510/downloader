// A small window in the program's own colours: the very first start while it unpacks, and the question after a crash.
using System;
using System.Drawing;
using System.Drawing.Drawing2D;
using System.Drawing.Text;
using System.Linq;
using System.Windows.Forms;

sealed class Notice : StyledWindow
{
    // Everything is placed for 100% scaling, on a grid of 4 so that edges stay sharp at 125, 150 and 175%.
    const int PageWidth = 400, PageHeight = 288, Middle = PageWidth / 2;
    const int IconSize = 72, IconBottom = 108;
    const int HeadingTop = 120, HeadingHeight = 32;
    const int TextTop = 156, TextWidth = 352, TextRoom = 40;
    const int BarTop = 204, BarWidth = 240, BarHeight = 4;
    const int SignatureMiddle = 252, MarkSize = 24;
    const int ButtonTop = 220, ButtonWidth = 140, ButtonHeight = 36, ButtonGap = 12, RingWidth = 4;

    // Names of fonts end after 31 letters.
    readonly Font headingFont = Choose("Segoe UI Variable Display Semib", "Segoe UI Semibold", 22);
    readonly Font strongFont = Choose("Segoe UI Variable Text Semibold", "Segoe UI Semibold", 14);
    readonly Font textFont = Choose("Segoe UI Variable Text", "Segoe UI", 14);
    readonly Font smallFont = Choose("Segoe UI Variable Text", "Segoe UI", 12);

    readonly string heading, text, signature;
    readonly float textHeight;
    readonly PictureBox bar = new PictureBox();  // a control of its own, so that only the bar is painted again when it moves
    readonly Timer clock = new Timer { Interval = 15 };
    readonly Func<double> progress;
    double drawn;  // follows the progress smoothly
    Icon icon;

    Notice(Look look, string heading, string text)
        : base(look, Screen.FromPoint(Cursor.Position).Bounds)
    {
        this.heading = heading;
        this.text = text;
        using (Graphics screen = Graphics.FromHwnd(IntPtr.Zero))
            textHeight = screen.MeasureString(text, textFont, TextWidth).Height;
        FormBorderStyle = FormBorderStyle.None;
        DoubleBuffered = true;
        AccessibleDescription = heading + ". " + text;
        Bounds = Centred(Screen.FromPoint(Cursor.Position).WorkingArea, new Size(Scaled(PageWidth), Scaled(PageHeight + Longer)));
    }

    /// Signed by the maker, with a bar that follows the progress, which goes from 0 to 1.
    public Notice(Look look, string heading, string text, string signature, Func<double> progress)
        : this(look, heading, text)
    {
        this.signature = signature;
        this.progress = progress;
        bar.Paint += PaintBar;
        Controls.Add(bar);
        OnScalingChanged();
        clock.Tick += MoveBar;
        clock.Start();
    }

    /// Asks with two buttons. ShowDialog returns OK for the first one, which can be null if only closing makes sense.
    public Notice(Look look, string heading, string text, string yes, string no)
        : this(look, heading, text)
    {
        if (yes != null)
            AcceptButton = AddButton(yes, DialogResult.OK);
        CancelButton = AddButton(no, DialogResult.Cancel);
        AcceptButton = AcceptButton ?? CancelButton;
        OnScalingChanged();
    }

    /// There is room for two lines of text. More of them make the window higher.
    int Longer
    {
        get { return Math.Max(0, (int)textHeight - TextRoom); }
    }

    static Font Choose(string inWindows11, string inWindows10, float size)
    {
        var font = new Font(inWindows11, size, GraphicsUnit.Pixel);
        return font.Name == inWindows11 ? font : new Font(inWindows10, size, GraphicsUnit.Pixel);
    }

    Button AddButton(string caption, DialogResult result)
    {
        var button = new Button { Text = caption, DialogResult = result, FlatStyle = FlatStyle.Flat };
        button.FlatAppearance.BorderSize = 0;
        button.Paint += PaintButton;
        Controls.Add(button);
        return button;
    }

    void MoveBar(object sender, EventArgs e)
    {
        drawn += (progress() - drawn) * 0.04;
        bar.Invalidate();
    }

    protected override void OnScalingChanged()
    {
        icon = Native.LargeIcon(Scaled(IconSize));
        bar.Bounds = ScaledArea(Middle - BarWidth / 2, BarTop, BarWidth, BarHeight);
        Button[] buttons = Controls.OfType<Button>().ToArray();
        int left = Middle - (buttons.Length * (ButtonWidth + ButtonGap) - ButtonGap) / 2;
        foreach (Button button in buttons)
        {
            button.Bounds = ScaledArea(left - RingWidth, ButtonTop + Longer - RingWidth, ButtonWidth + 2 * RingWidth, ButtonHeight + 2 * RingWidth);
            left += ButtonWidth + ButtonGap;
        }
        Invalidate();
    }

    Rectangle ScaledArea(int left, int top, int width, int height)
    {
        return new Rectangle(Scaled(left), Scaled(top), Scaled(width), Scaled(height));
    }

    // --- Drawing ---

    protected override void OnPaint(PaintEventArgs e)
    {
        base.OnPaint(e);
        e.Graphics.DrawIcon(icon, Scaled(Middle) - icon.Width / 2, Scaled(IconBottom) - icon.Height);
        Prepare(e.Graphics);
        Write(e.Graphics, heading, headingFont, Look.Ink, new RectangleF(0, HeadingTop, PageWidth, HeadingHeight));
        Write(e.Graphics, text, textFont, Look.QuietInk, new RectangleF(Middle - TextWidth / 2, TextTop, TextWidth, textHeight + 1));
        if (signature != null)
            Sign(e.Graphics);
    }

    void PaintBar(object sender, PaintEventArgs e)
    {
        Prepare(e.Graphics);
        Fill(e.Graphics, new RectangleF(0, 0, BarWidth, BarHeight), BarHeight / 2, Mix(Look.Ground, Look.Ink, 0.11));
        Fill(e.Graphics, new RectangleF(0, 0, Math.Max(BarHeight, (float)drawn * BarWidth), BarHeight), BarHeight / 2, Look.Bar);
    }

    /// Like the buttons of the page. This paints over what Windows has drawn.
    void PaintButton(object sender, PaintEventArgs e)
    {
        var button = (Button)sender;
        bool strong = button == AcceptButton;
        Color colour = strong ? Look.Strong : Mix(Look.Ground, Look.Ink, 0.08);
        if (button.ClientRectangle.Contains(button.PointToClient(MousePosition)))
            colour = Mix(colour, strong ? Look.Ground : Look.Ink, MouseButtons == MouseButtons.Left ? 0.2 : 0.1);

        e.Graphics.Clear(Look.Ground);
        Prepare(e.Graphics);
        var place = new RectangleF(RingWidth, RingWidth, ButtonWidth, ButtonHeight);
        if (button.Focused && ShowFocusCues)  // only for people who use the keyboard
        {
            Fill(e.Graphics, RectangleF.Inflate(place, RingWidth, RingWidth), 12, Look.Strong);
            Fill(e.Graphics, RectangleF.Inflate(place, RingWidth / 2, RingWidth / 2), 10, Look.Ground);
        }
        Fill(e.Graphics, place, 8, colour);
        Write(e.Graphics, button.Text, strong ? strongFont : textFont, strong ? Look.StrongInk : Look.Ink, place);
    }

    void Sign(Graphics graphics)
    {
        float width = graphics.MeasureString(signature, smallFont).Width;
        float left = (float)Math.Round(Middle - (MarkSize + 4 + width) / 2);
        Write(graphics, signature, smallFont, Look.QuietInk, new RectangleF(left + MarkSize + 4, SignatureMiddle - MarkSize / 2, width, MarkSize));

        graphics.TranslateTransform(left, SignatureMiddle - MarkSize / 2);
        DrawMark(graphics, Look.QuietInk);
    }

    /// The maker's mark in a square of 24, like in the page: an X with play, a wedge that falls onto a bar, and sound in its quarters.
    static void DrawMark(Graphics graphics, Color colour)
    {
        var play = new[] { new PointF(1.75f, 6.81f), new PointF(6.94f, 12), new PointF(1.75f, 17.19f) };
        var wedge = new[] { new PointF(6.81f, 1.75f), new PointF(17.19f, 1.75f), new PointF(12, 6.94f) };
        using (var brush = new SolidBrush(colour))
        using (var line = new Pen(colour, 1.76f) { StartCap = LineCap.Round, EndCap = LineCap.Round })
        using (var edge = new Pen(colour, 1.5f) { LineJoin = LineJoin.Round })  // makes the corners round
        {
            graphics.DrawLine(line, 3.38f, 3.38f, 20.62f, 20.62f);
            graphics.DrawLine(line, 20.62f, 3.38f, 3.38f, 20.62f);
            foreach (PointF[] shape in new[] { play, wedge })
            {
                graphics.FillPolygon(brush, shape);
                graphics.DrawPolygon(edge, shape);
            }
        }
        Fill(graphics, new RectangleF(17, 10, 2, 4), 1, colour);
        Fill(graphics, new RectangleF(21, 6, 2, 12), 1, colour);
        Fill(graphics, new RectangleF(7, 20, 10, 3), 1.5f, colour);
    }

    /// From here on, everything is drawn in units of 100% scaling.
    void Prepare(Graphics graphics)
    {
        graphics.ScaleTransform(Dpi / 96f, Dpi / 96f);
        graphics.SmoothingMode = SmoothingMode.AntiAlias;
        graphics.PixelOffsetMode = PixelOffsetMode.Half;
        graphics.TextRenderingHint = TextRenderingHint.AntiAliasGridFit;
    }

    static void Write(Graphics graphics, string text, Font font, Color colour, RectangleF place)
    {
        using (var brush = new SolidBrush(colour))
        using (var centred = new StringFormat { Alignment = StringAlignment.Center, LineAlignment = StringAlignment.Center })
            graphics.DrawString(text, font, brush, place, centred);
    }

    static void Fill(Graphics graphics, RectangleF area, float radius, Color colour)
    {
        float across = 2 * radius;
        using (var shape = new GraphicsPath())
        using (var brush = new SolidBrush(colour))
        {
            shape.AddArc(area.Left, area.Top, across, across, 180, 90);
            shape.AddArc(area.Right - across, area.Top, across, across, 270, 90);
            shape.AddArc(area.Right - across, area.Bottom - across, across, across, 0, 90);
            shape.AddArc(area.Left, area.Bottom - across, across, across, 90, 90);
            graphics.FillPath(brush, shape);
        }
    }

    static Color Mix(Color colour, Color other, double share)
    {
        return Color.FromArgb(
            (int)Math.Round(colour.R + (other.R - colour.R) * share),
            (int)Math.Round(colour.G + (other.G - colour.G) * share),
            (int)Math.Round(colour.B + (other.B - colour.B) * share));
    }

    // --- A window without a title bar ---

    protected override CreateParams CreateParams
    {
        get
        {
            const int CS_DROPSHADOW = 0x20000, WS_MAXIMIZEBOX = 0x10000;
            CreateParams settings = base.CreateParams;
            settings.ClassStyle |= CS_DROPSHADOW;
            settings.Style &= ~WS_MAXIMIZEBOX;  // a double click would enlarge it
            return settings;
        }
    }

    protected override void OnHandleCreated(EventArgs e)
    {
        base.OnHandleCreated(e);
        Native.SetFrame(Handle, Native.DWMWA_CORNERS, Native.DWMWCP_ROUND);
    }

    protected override void WndProc(ref Message m)
    {
        base.WndProc(ref m);
        // The whole window can be dragged.
        if (m.Msg == Native.WM_NCHITTEST && (int)m.Result == Native.HTCLIENT)
            m.Result = (IntPtr)Native.HTCAPTION;
    }

    protected override void Dispose(bool disposing)
    {
        if (disposing)
            clock.Dispose();
        base.Dispose(disposing);
    }
}
