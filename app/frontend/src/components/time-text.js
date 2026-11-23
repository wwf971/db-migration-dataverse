// a time as the app shows it, always with the zone it was written in: 2026-11-10 23:38:30 +09.
// Read from the text itself (ISO 8601 with an offset, or the stamp of an asset, 20261105_13012598+09),
// so it says the same on every machine. A module of its own, imported by what is built without the
// app around it (the diagram viewer, frontend/viewer/)
export function timeShort(text) {
  if (!text) return '';
  const value = String(text);
  const stamp = value.match(/^(\d{4})(\d{2})(\d{2})_(\d{2})(\d{2})(\d{2})\d*([+-]\d{2,4})?$/);
  if (stamp) return `${stamp[1]}-${stamp[2]}-${stamp[3]} ${stamp[4]}:${stamp[5]}:${stamp[6]}${stamp[7] ? ` ${stamp[7]}` : ''}`;
  const iso = value.match(/^(\d{4}-\d{2}-\d{2})[T ](\d{2}:\d{2})(:\d{2})?(?:\.\d+)?(Z|[+-]\d{2}:?\d{2})?$/);
  if (!iso) return value.replace('T', ' ').slice(0, 19);
  const zone = !iso[4] ? '' : iso[4] === 'Z' ? ' +00' : ` ${iso[4].replace(':', '').replace(/00$/, '')}`;
  return `${iso[1]} ${iso[2]}${iso[3] ?? ':00'}${zone}`;
}

// now, in the zone of this machine, as timeShort reads it: 2026-11-24 09:12:40 +09
export function timeNowText() {
  const now = new Date();
  const offset = -now.getTimezoneOffset();
  const local = new Date(now.getTime() + offset * 60000).toISOString().slice(0, 19);
  const abs = Math.abs(offset);
  return `${local}${offset >= 0 ? '+' : '-'}${String(Math.floor(abs / 60)).padStart(2, '0')}:${String(abs % 60).padStart(2, '0')}`;
}
