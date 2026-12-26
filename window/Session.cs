// One run from the double click to the last window: unpack if needed, start the program, show its page.
using System;
using System.Diagnostics;
using System.IO;
using System.Reflection;
using System.Threading;
using System.Threading.Tasks;
using System.Windows.Forms;

sealed class Session : ApplicationContext
{
    const int DiskFull = unchecked((int)0x80070070);  // the number Windows has for this problem

    enum Ending { Closed, Stopped, NoWebView }

    readonly WindowMemory memory = WindowMemory.Load();
    Func<bool> reveal = () => true;  // brings the current window to the front, for a second start
    readonly TaskCompletionSource<bool> gaveUp = new TaskCompletionSource<bool>();
    Notice waiting;                  // only on the very first start; the person can close it, which completes gaveUp
    bool worked;                     // the page was there at least once

    public Session(SingleInstance instance, bool repair)
    {
        SynchronizationContext ui = SynchronizationContext.Current;
        // While this one is only saving downloads after its window was closed, it does not answer: the other one takes over.
        instance.Listen(delegate { ui.Post(delegate { if (reveal()) instance.Answer(); }, null); });
        ui.Post(delegate { Run(repair); }, null);  // not right now: ExitThread only works once the message loop runs
    }

    async void Run(bool repair)
    {
        string problem = null;
        bool damaged = false;  // this exe itself, which no new start can change
        try
        {
            if (await Work(repair) == Ending.Stopped)
                problem = worked ? Words.Now.NothingLost : Words.Now.WillRepair;
        }
        catch (Exception error)  // for example a full disk, or a virus scanner that blocks a file
        {
            ErrorLog.Write(error);
            problem = error.HResult == DiskFull ? Words.Now.DiskFull : error.Message;
            damaged = error is InvalidDataException;
        }
        StopWaiting();
        if (problem != null)
            AskToStartAgain(problem, !damaged);
        ExitThread();
    }

    async Task<Ending> Work(bool repair)
    {
        if ((repair || !Payload.IsUnpacked) && !await Unpack())
            return Ending.Closed;
        Ending ending = WebViews.CanShowOurPage ? await ShowInWindow() : Ending.NoWebView;
        return ending == Ending.NoWebView ? await ShowInBrowser() : ending;
    }

    /// False if the person closed the window before everything was unpacked.
    async Task<bool> Unpack()
    {
        Words words = Words.Now;
        var cancel = new CancellationTokenSource();
        waiting = new Notice(memory.Look, words.GettingReady, words.OnlyOnce, words.MadeBy, () => Payload.Progress * 0.95);
        waiting.FormClosed += delegate
        {
            if (waiting == null)
                return;  // it was not the person who closed it
            cancel.Cancel();
            gaveUp.TrySetResult(true);
        };
        waiting.Show();
        reveal = waiting.Reveal;
        try
        {
            await Payload.Unpack(cancel.Token);
            return true;
        }
        catch (OperationCanceledException)
        {
            return false;
        }
    }

    async Task<Ending> ShowInWindow()
    {
        var program = new LocalProgram(false);
        using (var window = new MainWindow(memory, program))
        {
            if (waiting == null)
                Show(window);
            Task<Task> end = Task.WhenAny(window.Finished, gaveUp.Task, window.Broken, program.Ended);
            Task opening = window.Open();
            await Task.WhenAny(opening, end);
            if (opening.IsFaulted && !end.IsCompleted)
            {
                ErrorLog.Write(opening.Exception);
                await program.Stop();
                return Ending.NoWebView;
            }
            if (await Task.WhenAny(end, window.Page.Loaded) == window.Page.Loaded)
            {
                worked = true;
                if (waiting != null)
                    Show(window);  // the very first start takes longer, so its window appears together with the page
                StopWaiting();
                ErrorLog.Watch(window.PassOnSignIn());
                ErrorLog.Watch(Task.Run(delegate { Payload.RemoveOthers(); }));
            }
            Task first = await end;
            await program.Stop();
            return first == window.Finished || first == gaveUp.Task ? Ending.Closed : Ending.Stopped;
        }
    }

    /// Without a new enough WebView2 the page opens in Edge, Chrome or any other browser, and the program notices when it is closed.
    async Task<Ending> ShowInBrowser()
    {
        var program = new LocalProgram(true);
        bool wanted = await Task.WhenAny(gaveUp.Task, program.Address) == program.Address;
        string address = wanted ? await program.Address : null;
        StopWaiting();
        if (address == null)
        {
            await program.Stop();
            return wanted ? Ending.Stopped : Ending.Closed;
        }
        worked = true;
        reveal = delegate { Browser.OpenAsApp(address); return true; };
        reveal();
        await program.Ended;
        return program.EndedWell ? Ending.Closed : Ending.Stopped;
    }

    void Show(MainWindow window)
    {
        window.Show();
        reveal = window.Reveal;
    }

    void StopWaiting()
    {
        Notice shown = waiting;
        waiting = null;
        if (shown != null)
            shown.Close();
    }

    void AskToStartAgain(string problem, bool canHelp)
    {
        Words words = Words.Now;
        using (var question = new Notice(memory.Look, worked ? words.Stopped : words.NotStarted, problem, canHelp ? words.StartAgain : null, words.Close))
        {
            reveal = question.Reveal;
            if (question.ShowDialog() == DialogResult.OK)
                // A new process, because this one keeps files open that may have to be unpacked again.
                Process.Start(new ProcessStartInfo(Assembly.GetExecutingAssembly().Location, worked ? "" : Program.Repair) { UseShellExecute = false });
        }
    }
}
