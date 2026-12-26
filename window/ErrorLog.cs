// Unexpected errors go to data\error.log, the same file the program behind the page writes to.
using System;
using System.IO;
using System.Text;
using System.Threading.Tasks;

static class ErrorLog
{
    public static void Write(Exception error)
    {
        try
        {
            Directory.CreateDirectory(Folders.Data);
            string file = Path.Combine(Folders.Data, "error.log");
            using (var stream = new FileStream(file, FileMode.Append, FileAccess.Write, FileShare.ReadWrite))
            using (var writer = new StreamWriter(stream, new UTF8Encoding(false)))
                writer.WriteLine("{0:yyyy-MM-dd HH:mm:ss} window: {1}", DateTime.Now, error);
        }
        catch (IOException) { }
        catch (UnauthorizedAccessException) { }
    }

    /// For work that nobody waits for, so that its errors do not get lost.
    public static async void Watch(Task work)
    {
        try
        {
            await work;
        }
        catch (Exception error)
        {
            Write(error);
        }
    }
}
