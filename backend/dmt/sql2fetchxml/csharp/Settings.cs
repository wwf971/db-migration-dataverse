// The settings of the batch. Each is looked for in three places, the first that has it wins:
//
//   the command line          --Output C:\out\result.csv
//   the environment           BATCH_OUTPUT            (the name in capitals, a dot written as _)
//   the file batch.settings   Output = C:\out\result.csv      (beside the program; # starts a comment)
//
// A secret (the connection string, when it holds one) belongs in the environment of the account the
// batch runs as, not in the file.
using System;
using System.Collections.Generic;
using System.IO;
using System.Text;

namespace {{Namespace}}
{
    public sealed class Settings
    {
        private readonly Dictionary<string, string> valueByName = new Dictionary<string, string>(StringComparer.OrdinalIgnoreCase);

        public static Settings Load(string[] args)
        {
            var settings = new Settings();
            var file = Path.Combine(AppContext.BaseDirectory, "batch.settings");
            if (File.Exists(file))
            {
                foreach (var line in File.ReadAllLines(file, Encoding.UTF8))
                {
                    var text = line.Trim();
                    var equal = text.IndexOf('=');
                    if (text.Length == 0 || text[0] == '#' || equal <= 0) continue;
                    settings.valueByName[text.Substring(0, equal).Trim()] = text.Substring(equal + 1).Trim();
                }
            }
            for (var index = 0; index + 1 < args.Length; index += 2)
            {
                if (!args[index].StartsWith("--", StringComparison.Ordinal)) throw new ArgumentException("A setting is given as --Name value, not " + args[index]);
                settings.valueByName["arg:" + args[index].Substring(2)] = args[index + 1];
            }
            if (args.Length % 2 != 0) throw new ArgumentException("The setting " + args[args.Length - 1] + " has no value.");
            return settings;
        }

        /// <summary>A setting, null when it is given nowhere.</summary>
        public string Get(string name)
        {
            string value;
            if (valueByName.TryGetValue("arg:" + name, out value)) return value;
            value = Environment.GetEnvironmentVariable("BATCH_" + name.Replace('.', '_').ToUpperInvariant());
            if (!string.IsNullOrEmpty(value)) return value;
            return valueByName.TryGetValue(name, out value) ? value : null;
        }

        public string Get(string name, string fallback)
        {
            var value = Get(name);
            return string.IsNullOrEmpty(value) ? fallback : value;
        }

        /// <summary>A setting the batch cannot run without.</summary>
        public string Require(string name)
        {
            var value = Get(name);
            if (string.IsNullOrEmpty(value))
            {
                throw new InvalidOperationException("The setting " + name + " is missing: give it as --" + name + " value, as the environment variable BATCH_"
                    + name.Replace('.', '_').ToUpperInvariant() + ", or as a line of batch.settings.");
            }
            return value;
        }

        /// <summary>A parameter of the statement that the text gives no value: Parameter.name of the settings, a text.</summary>
        public object Parameter(string name)
        {
            return Require("Parameter." + name);
        }
    }
}
