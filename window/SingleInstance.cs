// Only one Downloader runs at a time: a second start brings the first window to the front.
using System;
using System.Security.AccessControl;
using System.Security.Cryptography;
using System.Security.Principal;
using System.Text;
using System.Threading;

sealed class SingleInstance : IDisposable
{
    const int Patience = 15000;  // ms; one that is closing saves its downloads first

    readonly Mutex owner;
    readonly EventWaitHandle show, shown;
    RegisteredWaitHandle listening;
    bool claimed;

    public SingleInstance()
    {
        // Named after the folder, because its data is what two programs must not share.
        byte[] folder = Encoding.UTF8.GetBytes(Folders.Root.ToUpperInvariant());
        using (var hash = new SHA256Cng())
        {
            string name = @"Local\Downloader-" + BitConverter.ToString(hash.ComputeHash(folder), 0, 8).Replace("-", "");
            // One that runs as administrator would otherwise keep a normal start out.
            IdentityReference person = WindowsIdentity.GetCurrent().User;
            var ownerRules = new MutexSecurity();
            ownerRules.AddAccessRule(new MutexAccessRule(person, MutexRights.FullControl, AccessControlType.Allow));
            var showRules = new EventWaitHandleSecurity();
            showRules.AddAccessRule(new EventWaitHandleAccessRule(person, EventWaitHandleRights.FullControl, AccessControlType.Allow));
            bool isNew;
            owner = new Mutex(false, name, out isNew, ownerRules);
            show = new EventWaitHandle(false, EventResetMode.AutoReset, name + "-show", out isNew, showRules);
            shown = new EventWaitHandle(false, EventResetMode.ManualReset, name + "-shown", out isNew, showRules);  // for all that are waiting
        }
    }

    /// True if this start is the one that runs. Otherwise the window of the other one was brought to the front.
    public bool Claim()
    {
        claimed = Acquire(new WaitHandle[] { owner }, 0);
        if (!claimed)
        {
            Native.LetOthersComeToFront();
            shown.Reset();
            show.Set();
            // One that is just closing does not answer, and this one takes over as soon as it is gone.
            claimed = Acquire(new WaitHandle[] { owner, shown }, Patience);
        }
        return claimed;
    }

    /// Calls back on another thread whenever the program is started again.
    public void Listen(Action startedAgain)
    {
        listening = ThreadPool.RegisterWaitForSingleObject(show, delegate { startedAgain(); }, null, Timeout.Infinite, false);
    }

    /// Tells the second start that the window is visible, so it can end.
    public void Answer()
    {
        shown.Set();
    }

    public void Dispose()
    {
        if (listening != null)
            listening.Unregister(null);
        if (claimed)
            owner.ReleaseMutex();
        owner.Dispose();
        show.Dispose();
        shown.Dispose();
    }

    static bool Acquire(WaitHandle[] handles, int milliseconds)
    {
        try
        {
            return WaitHandle.WaitAny(handles, milliseconds) == 0;
        }
        catch (AbandonedMutexException)
        {
            return true;  // the other one crashed
        }
    }
}
