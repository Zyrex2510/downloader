// Windows functions that .NET Framework has no wrapper for.
using System;
using System.Drawing;
using System.Runtime.InteropServices;

static class Native
{
    public const int WM_NCHITTEST = 0x0084, WM_NCACTIVATE = 0x0086, WM_DPICHANGED = 0x02E0;
    public const int HTCLIENT = 1, HTCAPTION = 2;
    public const int SW_RESTORE = 9;
    public const int DWMWA_DARK_MODE = 20, DWMWA_DARK_MODE_2019 = 19, DWMWA_CORNERS = 33, DWMWA_CAPTION_COLOUR = 35, DWMWA_TEXT_COLOUR = 36;
    public const int DWMWCP_ROUND = 2;
    const int WM_SETICON = 0x0080;
    const int SM_CXSMICON = 49;
    const int MONITOR_DEFAULTTONEAREST = 2;
    const int ANY_PROCESS = -1;
    const uint SWP_NOZORDER = 0x0004, SWP_NOACTIVATE = 0x0010;
    const ushort PROCESSOR_ARCHITECTURE_ARM64 = 12;
    static readonly IntPtr IconOfThisExe = (IntPtr)32512;  // the number the C# compiler gives it

    // --- Bringing windows to the front ---

    [DllImport("user32.dll")]
    public static extern bool SetForegroundWindow(IntPtr window);

    [DllImport("user32.dll")]
    public static extern IntPtr GetForegroundWindow();

    [DllImport("user32.dll")]
    public static extern bool ShowWindow(IntPtr window, int how);

    [DllImport("user32.dll")]
    static extern bool AllowSetForegroundWindow(int process);

    /// Windows only lets the program that was just started come to the front; this passes that right on.
    public static void LetOthersComeToFront()
    {
        AllowSetForegroundWindow(ANY_PROCESS);
    }

    // --- Title bar and icons ---

    [DllImport("dwmapi.dll")]
    static extern int DwmSetWindowAttribute(IntPtr window, int attribute, ref int value, int size);

    /// False if this version of Windows does not know the attribute.
    public static bool SetFrame(IntPtr window, int attribute, int value)
    {
        return DwmSetWindowAttribute(window, attribute, ref value, sizeof(int)) == 0;
    }

    [DllImport("user32.dll")]
    public static extern IntPtr SendMessage(IntPtr window, int message, IntPtr wParam, IntPtr lParam);

    [DllImport("user32.dll")]
    static extern int GetSystemMetricsForDpi(int index, int dpi);

    [DllImport("comctl32.dll")]
    static extern int LoadIconWithScaleDown(IntPtr module, IntPtr name, int width, int height, out IntPtr icon);

    [DllImport("kernel32.dll", CharSet = CharSet.Unicode)]
    static extern IntPtr GetModuleHandle(string name);

    /// The icon of this exe in exactly this size. It is scaled down if it was not drawn for this size.
    static Icon AppIcon(int size)
    {
        IntPtr icon;
        return LoadIconWithScaleDown(GetModuleHandle(null), IconOfThisExe, size, size, out icon) == 0
            ? Icon.FromHandle(icon)
            : SystemIcons.Application;
    }

    /// The size for title bars and for the place next to the clock.
    public static Icon SmallIcon(int dpi)
    {
        return AppIcon(GetSystemMetricsForDpi(SM_CXSMICON, dpi));
    }

    /// The icon in about this size: a little smaller or larger if it was drawn for that, because scaling blurs it.
    public static Icon LargeIcon(int size)
    {
        int drawn = Array.Find(new[] { 72, 96, 128, 256 }, one => Math.Abs(one - size) * 8 <= size);
        return AppIcon(drawn > 0 ? drawn : size);
    }

    /// Gives a window its icons for the title bar and for the taskbar. The taskbar shows them 24 pixels wide at 100%,
    /// and would scale down the larger one that a Form has.
    public static void SetIcons(IntPtr window, int dpi)
    {
        SendMessage(window, WM_SETICON, (IntPtr)0, SmallIcon(dpi).Handle);
        SendMessage(window, WM_SETICON, (IntPtr)1, AppIcon(24 * dpi / 96).Handle);
    }

    // --- Screens with different scaling ---

    [StructLayout(LayoutKind.Sequential)]
    public struct Rect
    {
        public int Left, Top, Right, Bottom;
    }

    [DllImport("user32.dll")]
    static extern IntPtr MonitorFromRect(ref Rect area, int otherwise);

    [DllImport("shcore.dll")]
    static extern int GetDpiForMonitor(IntPtr monitor, int kind, out int x, out int y);

    [DllImport("user32.dll")]
    static extern bool AdjustWindowRectExForDpi(ref Rect area, int style, bool menu, int extendedStyle, int dpi);

    [DllImport("user32.dll")]
    static extern bool SetWindowPos(IntPtr window, IntPtr after, int x, int y, int width, int height, uint flags);

    /// Scaling of the screen this area is on: 96 is 100%, 144 is 150%.
    public static int DpiAt(Rectangle area)
    {
        var rect = new Rect { Left = area.Left, Top = area.Top, Right = area.Right, Bottom = area.Bottom };
        int dpi, same;
        return GetDpiForMonitor(MonitorFromRect(ref rect, MONITOR_DEFAULTTONEAREST), 0, out dpi, out same) == 0 ? dpi : 96;
    }

    /// How much the title bar and borders add to the size of a window.
    public static Size FrameSize(int style, int extendedStyle, int dpi)
    {
        var rect = new Rect();
        AdjustWindowRectExForDpi(ref rect, style, false, extendedStyle, dpi);
        return new Size(rect.Right - rect.Left, rect.Bottom - rect.Top);
    }

    /// Follows the new place and size Windows suggests in WM_DPICHANGED.
    public static void MoveTo(IntPtr window, IntPtr suggested)
    {
        var rect = (Rect)Marshal.PtrToStructure(suggested, typeof(Rect));
        SetWindowPos(window, IntPtr.Zero, rect.Left, rect.Top, rect.Right - rect.Left, rect.Bottom - rect.Top, SWP_NOZORDER | SWP_NOACTIVATE);
    }

    // --- Processor ---

    [StructLayout(LayoutKind.Sequential)]
    struct SystemInfo
    {
        public ushort Architecture, Reserved;
        public uint PageSize;
        public IntPtr LowestAddress, HighestAddress, Processors;
        public uint ProcessorCount, ProcessorType, Granularity;
        public ushort Level, Revision;
    }

    [DllImport("kernel32.dll")]
    static extern void GetSystemInfo(out SystemInfo info);

    /// True when this process itself runs as ARM64 code, not when Windows translates x64 code.
    public static bool RunsOnArm64()
    {
        SystemInfo info;
        GetSystemInfo(out info);
        return info.Architecture == PROCESSOR_ARCHITECTURE_ARM64;
    }
}
