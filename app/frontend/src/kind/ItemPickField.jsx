// What an action takes, chosen among what is found by type (doc/dmt_core_resource.md#slots-and-what-is-found-by-type):
// every item of the workspace that is of the type asked for, whoever holds it (a database, a plugin that loaded
// one from a file), each with who holds it and when it was made; Load from a file… stands with the list.
//
//   <ItemPickField type label value onChange loadInto? firstOf? height? empty? />
//     value      the references chosen: [{ resource, item, type, name, version? }]
//     loadInto   the resource a file is loaded into (a plugin loading the type): with it, Load from a file…
//     firstOf    { kind, id }: the resource whose items come first, and are chosen at first when nothing is
//                (the page the form was opened from)
//     onFound    (itemList) => …: what was found, each time it is read
//
// One reference of an item is its key here (kind-act.js refKeyOf): a version named is a choice of its own.
import { useCallback, useEffect, useMemo, useState } from 'react';
import { observer } from 'mobx-react-lite';
import Alert from '@mui/material/Alert';
import Stack from '@mui/material/Stack';
import Typography from '@mui/material/Typography';
import FileOpenOutlined from '@mui/icons-material/FileOpenOutlined';
import { ActionButton, timeShort } from '@wwf971/react-comp-misc/mui';
import { NameTickList } from '@wwf971/react-comp-misc/mui/NameTickList.jsx';
import { KIND } from '../resource.js';
import { store } from '../store.js';
import { t } from '../i18n.js';
import { itemFind, itemLoadPick, kindListGet, kindOf, refIsOf, refKeyOf } from './kind-act.js';
import { originTextOf } from './KindParts.jsx';

// who holds an item, in a few words: a database by its name, a plugin by how the item came to it
const holderTextOf = (found) => {
  const resource = found.ref.resource;
  if (kindOf(resource.kind)?.isPlugin) return originTextOf(found) || t(resource.name);
  return `${t(KIND[resource.kind]?.one ?? resource.kind)} ${resource.name}`;
};

const noteOf = (found) => [found.summary?.tableCount ? t('{count} tables', { count: found.summary.tableCount }) : '', found.time ? timeShort(found.time) : ''].filter(Boolean).join(' · ');

export const ItemPickField = observer(function ItemPickField({ type, label, value, onChange, loadInto, firstOf, height = 180, empty, onFound }) {
  const [found, setFound] = useState(null);
  const [error, setError] = useState('');
  const read = useCallback(() => Promise.all([kindListGet(), itemFind(type)]).then(([, list]) => { setFound(list); setError(''); onFound?.(list); return list; })
    .catch((problem) => { setFound([]); setError(problem.message); return []; }), [type]); // eslint-disable-line react-hooks/exhaustive-deps
  useEffect(() => {
    read().then((list) => {
      // opened from the page of a resource: its items are what is meant, until another is chosen
      if (firstOf && value.length === 0) onChange(list.filter((one) => refIsOf(one.ref, firstOf.kind, firstOf.id)).map((one) => one.ref));
    });
  }, [read]); // eslint-disable-line react-hooks/exhaustive-deps
  const rowList = useMemo(() => {
    const list = [...(found ?? [])];
    // what was chosen and is not found any more stays in the list, said so: nothing is dropped in silence
    for (const ref of value) if (!list.some((one) => refKeyOf(one.ref) === refKeyOf(ref))) list.push({ ref, isGone: true });
    const rank = (one) => (firstOf && refIsOf(one.ref, firstOf.kind, firstOf.id) ? 0 : 1);
    return list.map((one, index) => ({ one, index })).sort((a, b) => rank(a.one) - rank(b.one) || a.index - b.index).map(({ one }) => one);
  }, [found, value, firstOf?.kind, firstOf?.id]); // eslint-disable-line react-hooks/exhaustive-deps
  const itemList = rowList.map((one) => ({ id: refKeyOf(one.ref), name: one.ref.name || one.ref.item, sub: one.isGone ? t('not here any more') : holderTextOf(one),
    note: one.isGone ? '' : noteOf(one), badge: one.ref.version ? 'version' : '' }));
  const refByKey = new Map(rowList.map((one) => [refKeyOf(one.ref), one.ref]));
  const load = () => store.run(`item-load:${type}`, async () => {
    const item = await itemLoadPick(loadInto);
    if (!item) return;
    await read();
    onChange([...value, item.ref]);
  });
  return (
    <Stack spacing={0.75}>
      <Stack direction="row" spacing={1} sx={{ alignItems: 'center', minHeight: 30 }}>
        <Typography variant="subtitle2" sx={{ flex: 1, minWidth: 0 }}>{t(label)}</Typography>
        {loadInto && <ActionButton size="small" icon={<FileOpenOutlined />} busyKey={`item-load:${type}`} onClick={load}>Load from a file…</ActionButton>}
      </Stack>
      {error && <Alert severity="error">{error}</Alert>}
      <NameTickList itemList={itemList} valueList={value.map(refKeyOf)} height={height} empty={found === null ? 'Reading…' : empty ?? 'Nothing of this kind is in the workspace yet.'}
        onChange={(keyList) => onChange(keyList.map((key) => refByKey.get(key)).filter(Boolean))}
        countText={(ticked, total) => t('{count} of {total} chosen', { count: ticked, total })} />
    </Stack>
  );
});
