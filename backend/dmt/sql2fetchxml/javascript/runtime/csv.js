// The result written as a CSV file: one line per row, the columns in the order of the SELECT list.
// Node.js: the file is written with node:fs. utf-8 and utf-16le are built in; another encoding
// (shift_jis) is written by the package iconv-lite when it is installed beside the batch.
import { existsSync, mkdirSync, renameSync, rmSync, writeFileSync } from 'node:fs';
import { dirname, resolve } from 'node:path';
import { Sql } from './sql.js';

export const Csv = {
  /** The text of the file. header: name (the names of the columns), label (what their comments call them), none. */
  text(columnList, rows, header = 'name') {
    const lineList = [];
    if (String(header).toLowerCase() !== 'none') {
      const isLabel = String(header).toLowerCase() === 'label';
      lineList.push(line(columnList.map((column) => (isLabel && column.label ? column.label : column.name))));
    }
    for (const row of rows) lineList.push(line(columnList.map((column) => Sql.toText(row.get(column.name)) ?? '')));
    return lineList.map((one) => `${one}\r\n`).join('');
  },

  /** The file written beside its place and moved there: a file half written is never taken for the result. */
  async write(path, columnList, rows, encoding = 'utf-8', header = 'name') {
    const bytes = await encode(Csv.text(columnList, rows, header), encoding);
    const folder = dirname(resolve(path));
    if (!existsSync(folder)) mkdirSync(folder, { recursive: true });
    const partial = `${path}.partial`;
    writeFileSync(partial, bytes);
    if (existsSync(path)) rmSync(path);
    renameSync(partial, path);
  },
};

function line(values) {
  return values.map((value) => (/[",\r\n]/.test(value) ? `"${value.replace(/"/g, '""')}"` : value)).join(',');
}

// utf-8 is written with its mark at the start, so that Excel reads it as utf-8
async function encode(text, encoding) {
  const name = String(encoding).toLowerCase();
  if (name === 'utf-8' || name === 'utf8') return Buffer.concat([Buffer.from([0xef, 0xbb, 0xbf]), Buffer.from(text, 'utf8')]);
  if (name === 'utf-16le' || name === 'utf-16' || name === 'unicode') return Buffer.concat([Buffer.from([0xff, 0xfe]), Buffer.from(text, 'utf16le')]);
  let iconv;
  try {
    iconv = (await import('iconv-lite')).default;
  } catch {
    throw new Error(`The encoding ${encoding} needs the package iconv-lite: run "npm install iconv-lite" in the folder of the batch, or write utf-8.`);
  }
  if (!iconv.encodingExists(name)) throw new Error(`There is no encoding ${encoding}.`);
  return iconv.encode(text, name);
}
