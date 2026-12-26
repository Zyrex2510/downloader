// One JSON object: from the page, from the program, or from a file in the data folder.
using System;
using System.Collections.Generic;
using System.IO;
using System.Web.Script.Serialization;

sealed class JsonObject
{
    readonly Dictionary<string, object> values;

    /// Anything that is not a JSON object becomes an empty one.
    public JsonObject(string json)
    {
        try
        {
            values = new JavaScriptSerializer().DeserializeObject(json ?? "") as Dictionary<string, object>;
        }
        catch (ArgumentException) { }
        catch (InvalidOperationException) { }
        values = values ?? new Dictionary<string, object>();
    }

    /// Empty if the file is not there or cannot be read.
    public static JsonObject ReadFile(string file)
    {
        string json = null;
        try
        {
            json = File.ReadAllText(file);
        }
        catch (IOException) { }
        catch (UnauthorizedAccessException) { }
        return new JsonObject(json);
    }

    public static string Write(object value)
    {
        return new JavaScriptSerializer().Serialize(value);
    }

    public string Text(string name)
    {
        return Value(name) as string;
    }

    public bool Flag(string name)
    {
        return true.Equals(Value(name));
    }

    public double? Number(string name)
    {
        object value = Value(name);
        return value is int || value is long || value is decimal || value is double ? Convert.ToDouble(value) : (double?)null;
    }

    object Value(string name)
    {
        object value;
        return values.TryGetValue(name, out value) ? value : null;
    }
}
