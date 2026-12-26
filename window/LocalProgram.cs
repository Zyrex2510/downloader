// The Python program behind the page. It has no window of its own and only answers on 127.0.0.1.
using System;
using System.Diagnostics;
using System.IO;
using System.Linq;
using System.Net;
using System.Security.Cryptography;
using System.Text;
using System.Threading.Tasks;

sealed class LocalProgram
{
    const int StartLimit = 60000;  // ms; normally half a second, but a virus scanner can make the first start long
    const int StopLimit = 7000;    // ms; the program needs up to 5 seconds to save unfinished downloads

    readonly Process process = new Process();
    readonly TaskCompletionSource<bool> ended = new TaskCompletionSource<bool>();
    string key = NewKey();
    string home;

    /// The address of the page, or null if the program did not start.
    public readonly Task<string> Address;

    /// Without our window the program counts open pages itself and stops after the last one.
    public LocalProgram(bool untilClosed)
    {
        process.StartInfo = new ProcessStartInfo
        {
            FileName = Path.Combine(Folders.App, @"runtime\pythonw.exe"),
            Arguments = CommandLine(
                Path.Combine(Folders.App, @"program\app.py"), untilClosed ? "--until-closed" : "--window",
                "--data", Folders.Data, "--tools", Path.Combine(Folders.App, "tools")),
            WorkingDirectory = Folders.App,
            UseShellExecute = false,
            CreateNoWindow = true,
            RedirectStandardInput = true,
            RedirectStandardOutput = true,
        };
        process.EnableRaisingEvents = true;
        process.Exited += delegate { ended.TrySetResult(true); };

        Environment.SetEnvironmentVariable("DOWNLOADER_KEY", key);  // the program inherits it
        process.Start();
        Environment.SetEnvironmentVariable("DOWNLOADER_KEY", null);
        Address = ReadAddress();
    }

    /// Completes when the program has ended, for whatever reason.
    public Task Ended
    {
        get { return ended.Task; }
    }

    public bool EndedWell
    {
        get { return process.HasExited && process.ExitCode == 0; }
    }

    /// Asks the program to save everything and end. One that doesn't is stopped.
    public async Task Stop()
    {
        process.StandardInput.Close();
        await Task.WhenAny(Ended, Task.Delay(StopLimit));
        try
        {
            process.Kill();
        }
        catch (InvalidOperationException) { }  // it has already ended
        catch (System.ComponentModel.Win32Exception) { }  // it is just ending
    }

    /// Sends the program something that only this window knows.
    public async Task Send(string path, object body)
    {
        using (var client = new WebClient { Proxy = null, Encoding = Encoding.UTF8 })
        {
            client.Headers["X-Key"] = key;
            client.Headers["Content-Type"] = "application/json";
            await client.UploadStringTaskAsync(home + path, JsonObject.Write(body));
        }
    }

    async Task<string> ReadAddress()
    {
        Task<string> line = process.StandardOutput.ReadLineAsync();
        if (await Task.WhenAny(line, Task.Delay(StartLimit)) != line)
            return null;
        var started = new JsonObject(await line);
        double? port = started.Number("port");
        if (port == null)
            return null;
        key = started.Text("key") ?? key;
        home = "http://127.0.0.1:" + (int)port + "/";
        return home + "?key=" + key;
    }

    static string NewKey()
    {
        var random = new byte[32];
        using (var source = new RNGCryptoServiceProvider())
            source.GetBytes(random);
        return Convert.ToBase64String(random).TrimEnd('=').Replace('+', '-').Replace('/', '_');
    }

    /// Folder names can contain spaces and other special characters, but never a quotation mark.
    static string CommandLine(params string[] arguments)
    {
        return string.Join(" ", arguments.Select(argument => "\"" + argument + "\""));
    }
}
