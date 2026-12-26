// data\window.json: where the window was and which colours it had, for the next start.
using System;
using System.Drawing;
using System.IO;

sealed class WindowMemory
{
    static readonly string Saved = Path.Combine(Folders.Data, "window.json");

    public Point? Corner;                       // on the screen, in its pixels
    public Size Page = new Size(1180, 780);     // inside the borders, at 100% scaling
    public bool Maximised;
    public Look Look = Look.LikeWindows();

    public static WindowMemory Load()
    {
        var memory = new WindowMemory();
        JsonObject saved = JsonObject.ReadFile(Saved);
        double? x = saved.Number("x"), y = saved.Number("y"), width = saved.Number("width"), height = saved.Number("height");
        if (x != null && y != null && width > 0 && height > 0)
        {
            memory.Corner = new Point((int)x, (int)y);
            memory.Page = new Size((int)width, (int)height);
        }
        memory.Maximised = saved.Flag("maximised");
        memory.Look = Look.From(saved) ?? memory.Look;
        return memory;
    }

    public void Save()
    {
        Point corner = Corner ?? Point.Empty;
        try
        {
            Directory.CreateDirectory(Folders.Data);
            File.WriteAllText(Saved, JsonObject.Write(new
            {
                x = corner.X, y = corner.Y, width = Page.Width, height = Page.Height, maximised = Maximised,
                dark = Look.Dark, colour = Look.Write(Look.Ground), text = Look.Write(Look.Ink),
            }));
        }
        catch (IOException) { }  // the next start then opens in the default place
        catch (UnauthorizedAccessException) { }
    }
}
