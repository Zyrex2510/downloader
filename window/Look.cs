// The colours of the program. The page tells its ground and ink, which the title bar follows;
// the other colours are for our own small window, see Notice.
using System;
using System.Drawing;
using System.Globalization;
using System.Text.RegularExpressions;
using Microsoft.Win32;

sealed class Look
{
    const string WindowsTheme = @"HKEY_CURRENT_USER\Software\Microsoft\Windows\CurrentVersion\Themes\Personalize";

    public bool Dark { get; private set; }
    public Color Ground { get; private set; }
    public Color Ink { get; private set; }
    public Color QuietInk { get; private set; }
    public Color Strong { get; private set; }     // the button that matters most
    public Color StrongInk { get; private set; }
    public Color Bar { get; private set; }

    /// Light or dark like Windows, until the page has told its colours for the first time.
    public static Look LikeWindows()
    {
        return Standard(0.Equals(Registry.GetValue(WindowsTheme, "AppsUseLightTheme", 1)));
    }

    /// Null if the colours are missing or not written like "#1b1b1f".
    public static Look From(JsonObject message)
    {
        string ground = message.Text("colour"), ink = message.Text("text");
        if (!IsColour(ground) || !IsColour(ink))
            return null;
        Look look = Standard(message.Flag("dark"));
        look.Ground = Read(ground);
        look.Ink = Read(ink);
        return look;
    }

    /// Gives the title bar these colours. Windows 10 only knows light and dark.
    public void ApplyTo(IntPtr window)
    {
        int dark = Dark ? 1 : 0;
        if (!Native.SetFrame(window, Native.DWMWA_DARK_MODE, dark))
            Native.SetFrame(window, Native.DWMWA_DARK_MODE_2019, dark);
        bool coloured = Native.SetFrame(window, Native.DWMWA_CAPTION_COLOUR, ColorTranslator.ToWin32(Ground));
        Native.SetFrame(window, Native.DWMWA_TEXT_COLOUR, ColorTranslator.ToWin32(Ink));
        if (!coloured)
        {
            // Windows 10 only repaints the title bar when the window becomes active or inactive.
            bool active = Native.GetForegroundWindow() == window;
            Native.SendMessage(window, Native.WM_NCACTIVATE, (IntPtr)(active ? 0 : 1), IntPtr.Zero);
            Native.SendMessage(window, Native.WM_NCACTIVATE, (IntPtr)(active ? 1 : 0), IntPtr.Zero);
        }
    }

    public static string Write(Color colour)
    {
        return string.Format(CultureInfo.InvariantCulture, "#{0:x2}{1:x2}{2:x2}", colour.R, colour.G, colour.B);
    }

    static Look Standard(bool dark)
    {
        return dark
            ? new Look
            {
                Dark = true, Ground = Read("#1e2522"), Ink = Read("#edf2ef"), QuietInk = Read("#b7c3bd"),
                Strong = Read("#c3e8d6"), StrongInk = Read("#10291f"), Bar = Read("#7fdcaa"),
            }
            : new Look
            {
                Ground = Read("#e4eae7"), Ink = Read("#172720"), QuietInk = Read("#53605a"),
                Strong = Read("#12483a"), StrongInk = Read("#ffffff"), Bar = Read("#077649"),
            };
    }

    static bool IsColour(string text)
    {
        return text != null && Regex.IsMatch(text, @"^#[0-9a-fA-F]{6}\z");
    }

    static Color Read(string colour)
    {
        return ColorTranslator.FromHtml(colour);
    }
}
