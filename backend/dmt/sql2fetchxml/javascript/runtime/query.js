// The FetchXML queries of the batch: the files of the folder query, beside the program. They are
// read as they stand there, so a query can be looked at (and tried in a FetchXML tool) without the
// source. Node.js: the files are read with node:fs.
import { existsSync, readFileSync } from 'node:fs';
import { fileURLToPath } from 'node:url';

const textByName = new Map();

/** The text of a query of the folder query, by its file name. */
export function query(fileName) {
  if (!textByName.has(fileName)) {
    const path = fileURLToPath(new URL(`../query/${fileName}`, import.meta.url));
    if (!existsSync(path)) throw new Error(`The query ${fileName} is missing: the folder query stands beside the program (${path}).`);
    textByName.set(fileName, readFileSync(path, 'utf8'));
  }
  return textByName.get(fileName);
}
