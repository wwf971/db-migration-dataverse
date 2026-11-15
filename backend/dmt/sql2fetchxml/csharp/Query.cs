// The FetchXML queries of the batch: the files of the folder Query, which are copied beside the
// program when it is built. They are read as they stand there, so a query can be looked at (and
// tried in a FetchXML tool) without the source.
using System;
using System.IO;
using System.Text;

namespace {{Namespace}}
{
    public static class Query
    {
        /// <summary>The text of a query of the folder Query, by its file name.</summary>
        public static string Text(string fileName)
        {
            var path = Path.Combine(AppContext.BaseDirectory, "Query", fileName);
            if (!File.Exists(path)) throw new FileNotFoundException("The query " + fileName + " is missing: the folder Query stands beside the program.", path);
            return File.ReadAllText(path, Encoding.UTF8);
        }
    }
}
