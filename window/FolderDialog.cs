// The folder dialog of current Windows versions; the one in .NET Framework is the old tree view.
using System;
using System.Runtime.InteropServices;

static class FolderDialog
{
    const int FOS_PICKFOLDERS = 0x20, FOS_FORCEFILESYSTEM = 0x40;
    const uint SIGDN_FILESYSPATH = 0x80058000;

    /// Returns the chosen folder, or null if the dialog was cancelled or did not work.
    public static string Show(IntPtr owner, string title, string start)
    {
        var dialog = (IFileDialog)new FileOpenDialog();
        try
        {
            int options;
            dialog.GetOptions(out options);
            dialog.SetOptions(options | FOS_PICKFOLDERS | FOS_FORCEFILESYSTEM);
            if (!string.IsNullOrEmpty(title))
                dialog.SetTitle(title);
            IShellItem folder;
            Guid kind = typeof(IShellItem).GUID;
            if (!string.IsNullOrEmpty(start) && SHCreateItemFromParsingName(start, IntPtr.Zero, ref kind, out folder) == 0)
                dialog.SetFolder(folder);

            if (dialog.Show(owner) != 0)
                return null;
            string path;
            dialog.GetResult(out folder);
            folder.GetDisplayName(SIGDN_FILESYSPATH, out path);
            return path;
        }
        catch (COMException error)
        {
            ErrorLog.Write(error);
            return null;
        }
        finally
        {
            Marshal.FinalReleaseComObject(dialog);
        }
    }

    [DllImport("shell32.dll", CharSet = CharSet.Unicode)]
    static extern int SHCreateItemFromParsingName(string path, IntPtr context, ref Guid kind, out IShellItem item);

    [ComImport, Guid("DC1C5A9C-E88A-4DDE-A5A1-60F82A20AEF7")]
    class FileOpenDialog { }

    // Both interfaces list their functions in Windows' own order. The ones never called here have no parameters.

    [ComImport, Guid("42F85136-DB7E-439C-85F1-E4075D135FC8"), InterfaceType(ComInterfaceType.InterfaceIsIUnknown)]
    interface IFileDialog
    {
        [PreserveSig] int Show(IntPtr owner);
        void SetFileTypes();
        void SetFileTypeIndex();
        void GetFileTypeIndex();
        void Advise();
        void Unadvise();
        void SetOptions(int options);
        void GetOptions(out int options);
        void SetDefaultFolder();
        void SetFolder(IShellItem folder);
        void GetFolder();
        void GetCurrentSelection();
        void SetFileName();
        void GetFileName();
        void SetTitle([MarshalAs(UnmanagedType.LPWStr)] string title);
        void SetOkButtonLabel();
        void SetFileNameLabel();
        void GetResult(out IShellItem item);
    }

    [ComImport, Guid("43826D1E-E718-42EE-BC55-A1E261C37BFE"), InterfaceType(ComInterfaceType.InterfaceIsIUnknown)]
    interface IShellItem
    {
        void BindToHandler();
        void GetParent();
        void GetDisplayName(uint kind, [MarshalAs(UnmanagedType.LPWStr)] out string name);
    }
}
