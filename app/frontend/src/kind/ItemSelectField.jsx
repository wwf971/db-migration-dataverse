// One item chosen among what is found by type (doc/dmt_core_resource.md#slots-and-what-is-found-by-type): every
// item of the workspace that is of the type asked for, whoever holds it, each with who holds it and when it was
// made; each version of an item kept in versions a choice of its own; Load from a file… beside the field.
//
//   <ItemSelectField type label value onChange loadInto? firstOf? emptyLabel? noteOf? isOffered? helperText? disabled? onFound? />
//     value        the reference chosen ({ resource, item, type, name, version? }), or null
//     loadInto     the resource a file is loaded into (a plugin loading the type): with it, Load from a file…
//     firstOf      { kind, id }: the resource whose item is chosen at first, and comes first
//     emptyLabel   what choosing none is called: with it, none can be chosen
//     noteOf       (found, version | null) => a few more words of a choice (what a scan was run with)
//     isOffered    (found, version | null) => false: the choice is greyed out
//     onFound      (foundList) => …: what was found, each time it is read
//
//   itemChoiceOf(foundList, ref)   { found, version } of a reference among what was found, or null
import { useCallback, useEffect, useMemo, useState } from 'react';
import { observer } from 'mobx-react-lite';
import Alert from '@mui/material/Alert';
import Box from '@mui/material/Box';
import Stack from '@mui/material/Stack';
import FileOpenOutlined from '@mui/icons-material/FileOpenOutlined';
import { ActionButton, SelectField, timeShort } from '@wwf971/react-comp-misc/mui';
import { KIND } from '../resource.js';
import { store } from '../store.js';
import { t } from '../i18n.js';
import { itemFind, itemLoadPick, kindListGet, kindOf, refIsOf, refKeyOf } from './kind-act.js';
import { originTextOf } from './KindParts.jsx';

const holderTextOf = (found) => {
  const resource = found.ref.resource;
  if (kindOf(resource.kind)?.isPlugin) return originTextOf(found) || t(resource.name);
  return `${t(KIND[resource.kind]?.one ?? resource.kind)} ${resource.name}`;
};

// the choices of what was found: an item kept in versions gives one a version, its head first and named by no version
function choiceListOf(foundList) {
  return foundList.flatMap((found) => (found.versionList?.length
    ? found.versionList.map((version) => ({ found, version, ref: version.isHead ? found.ref : { ...Object.fromEntries(Object.entries(found.ref).filter(([key]) => key !== 'hash')), version: version.version } }))
    : [{ found, version: null, ref: found.ref }]));
}

export function itemChoiceOf(foundList, ref) {
  if (!ref) return null;
  return choiceListOf(foundList ?? []).find((one) => refKeyOf(one.ref) === refKeyOf(ref)) ?? null;
}

export const ItemSelectField = observer(function ItemSelectField({ type, label, value, onChange, loadInto, firstOf, emptyLabel, noteOf, isOffered, helperText, disabled = false, onFound }) {
  const [foundList, setFoundList] = useState(null);
  const [error, setError] = useState('');
  const read = useCallback(() => Promise.all([kindListGet(), itemFind(type)]).then(([, list]) => { setFoundList(list); setError(''); onFound?.(list); return list; })
    .catch((problem) => { setFoundList([]); setError(problem.message); return []; }), [type]); // eslint-disable-line react-hooks/exhaustive-deps
  useEffect(() => {
    read().then((list) => {
      // opened from the page of a resource: what it holds is what is meant, until another is chosen
      const first = firstOf && !value ? list.find((one) => refIsOf(one.ref, firstOf.kind, firstOf.id)) : null;
      if (first) onChange(first.ref);
    });
  }, [read]); // eslint-disable-line react-hooks/exhaustive-deps
  const choiceList = useMemo(() => {
    const rank = (one) => (firstOf && refIsOf(one.ref, firstOf.kind, firstOf.id) ? 0 : 1);
    return choiceListOf(foundList ?? []).map((one, index) => ({ one, index })).sort((a, b) => rank(a.one) - rank(b.one) || a.index - b.index).map(({ one }) => one);
  }, [foundList, firstOf?.kind, firstOf?.id]); // eslint-disable-line react-hooks/exhaustive-deps
  const refByKey = new Map(choiceList.map((one) => [refKeyOf(one.ref), one.ref]));
  const key = value ? refKeyOf(value) : '';
  // what was chosen and is not found any more stays said in the field, so it is seen and chosen again
  const isGone = Boolean(value) && foundList !== null && !refByKey.has(key);
  const labelOf = ({ found, version }) => [found.ref.name || found.ref.item, holderTextOf(found), timeShort(version?.time ?? found.time), version?.isHead ? t('the head') : '', noteOf?.(found, version) ?? '']
    .filter(Boolean).join(' · ');
  const load = () => store.run(`item-load:${type}`, async () => {
    const item = await itemLoadPick(loadInto);
    if (!item) return;
    await read();
    onChange(item.ref);
  });
  return (
    <Box>
      {error && <Alert severity="error" sx={{ mb: 1 }}>{error}</Alert>}
      <Stack direction="row" spacing={1} sx={{ alignItems: 'flex-start' }}>
        <SelectField label={t(label)} value={isGone ? '' : key} disabled={disabled} helperText={helperText} sx={{ flex: 1, minWidth: 0 }}
          emptyLabel={isGone ? t('what was chosen is not here any more: choose again') : emptyLabel ?? (foundList === null ? t('Reading…') : choiceList.length ? t('Choose one') : t('Nothing of this kind is in the workspace yet.'))}
          onChange={(next) => onChange(next ? refByKey.get(next) ?? null : null)}
          optionList={choiceList.map((one) => ({ value: refKeyOf(one.ref), label: labelOf(one), disabled: isOffered ? isOffered(one.found, one.version) === false : false }))} />
        {loadInto && <ActionButton icon={<FileOpenOutlined />} busyKey={`item-load:${type}`} disabled={disabled} disabledWhy={t('It cannot be changed now.')} onClick={load} sx={{ flex: 'none', mt: 0.25 }}>Load from a file…</ActionButton>}
      </Stack>
    </Box>
  );
});
