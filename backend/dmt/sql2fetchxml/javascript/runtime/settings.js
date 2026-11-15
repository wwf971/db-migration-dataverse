// The settings of the batch. Each is looked for in three places, the first that has it wins:
//
//   the command line          --Output C:\out\result.csv
//   the environment           BATCH_OUTPUT            (the name in capitals, a dot written as _)
//   the file batch.settings   Output = C:\out\result.csv      (beside the program; # starts a comment)
//
// A secret (the connection string, when it holds one) belongs in the environment of the account the
// batch runs as, not in the file. Node.js: the file is read with node:fs.
import { existsSync, readFileSync } from 'node:fs';
import { fileURLToPath } from 'node:url';

export class Settings {
  constructor() {
    this.valueByName = new Map();
  }

  /** argv: what follows the name of the program on the command line (process.argv.slice(2)). */
  static load(argv = []) {
    const settings = new Settings();
    const file = fileURLToPath(new URL('../batch.settings', import.meta.url));
    if (existsSync(file)) {
      for (const line of readFileSync(file, 'utf8').replace(/^\uFEFF/, '').split(/\r?\n/)) {
        const text = line.trim();
        const equal = text.indexOf('=');
        if (text.length === 0 || text.startsWith('#') || equal <= 0) continue;
        settings.valueByName.set(text.slice(0, equal).trim().toLowerCase(), text.slice(equal + 1).trim());
      }
    }
    for (let index = 0; index + 1 < argv.length; index += 2) {
      if (!argv[index].startsWith('--')) throw new Error(`A setting is given as --Name value, not ${argv[index]}`);
      settings.valueByName.set(`arg:${argv[index].slice(2).toLowerCase()}`, argv[index + 1]);
    }
    if (argv.length % 2 !== 0) throw new Error(`The setting ${argv[argv.length - 1]} has no value.`);
    return settings;
  }

  /** A setting; fallback (null) when it is given nowhere. */
  get(name, fallback = null) {
    const key = name.toLowerCase();
    if (this.valueByName.has(`arg:${key}`)) return this.valueByName.get(`arg:${key}`);
    const environment = process.env[`BATCH_${name.replace(/\./g, '_').toUpperCase()}`];
    if (environment) return environment;
    const value = this.valueByName.get(key);
    return value === undefined || value === '' ? fallback : value;
  }

  /** A setting the batch cannot run without. */
  require(name) {
    const value = this.get(name);
    if (!value) {
      throw new Error(`The setting ${name} is missing: give it as --${name} value, as the environment variable BATCH_${name.replace(/\./g, '_').toUpperCase()}, or as a line of batch.settings.`);
    }
    return value;
  }

  /** A parameter of the statement that the text gives no value: Parameter.name of the settings, a text. */
  parameter(name) {
    return this.require(`Parameter.${name}`);
  }
}
