// Download progress on the program's button in the taskbar.
using System;
using System.Runtime.InteropServices;

static class Taskbar
{
    /// Windows sends this message when the button appears, and only then does it accept progress.
    public static readonly int ButtonCreated = RegisterWindowMessage("TaskbarButtonCreated");

    static readonly ITaskbarList3 taskbar = Connect();

    static ITaskbarList3 Connect()
    {
        var list = (ITaskbarList3)new TaskbarList();
        list.HrInit();
        return list;
    }

    /// State as in the page's message: "none", "normal", "paused" or "error". Percent from 0 to 100.
    public static void ShowProgress(IntPtr window, string state, double percent)
    {
        const int None = 0, Normal = 2, Error = 4, Paused = 8;
        int flag = state == "normal" ? Normal : state == "paused" ? Paused : state == "error" ? Error : None;
        if (flag != None)
            taskbar.SetProgressValue(window, (ulong)Math.Max(0, Math.Min(100, percent)), 100);
        taskbar.SetProgressState(window, flag);
    }

    [DllImport("user32.dll", CharSet = CharSet.Unicode)]
    static extern int RegisterWindowMessage(string name);

    [ComImport, Guid("56FDF344-FD6D-11D0-958A-006097C9A090")]
    class TaskbarList { }

    [ComImport, Guid("EA1AFB91-9E28-4B86-90E9-9E9F8A5EEFAF"), InterfaceType(ComInterfaceType.InterfaceIsIUnknown)]
    interface ITaskbarList3
    {
        [PreserveSig] int HrInit();
        [PreserveSig] int AddTab(IntPtr window);
        [PreserveSig] int DeleteTab(IntPtr window);
        [PreserveSig] int ActivateTab(IntPtr window);
        [PreserveSig] int SetActiveAlt(IntPtr window);
        [PreserveSig] int MarkFullscreenWindow(IntPtr window, [MarshalAs(UnmanagedType.Bool)] bool fullscreen);
        [PreserveSig] int SetProgressValue(IntPtr window, ulong done, ulong total);
        [PreserveSig] int SetProgressState(IntPtr window, int state);
    }
}
