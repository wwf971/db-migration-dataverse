// Tags of a thing as small badges (doc/dmt_impl_ui.md#tags): general purpose. What a tag means is the
// caller's, declared once as a registry of the tags it knows; the thing only carries their ids, so a new
// tag is a line of a registry and never a test of what the thing says. A tag the registry does not
// know is still drawn, by its id, in the quiet tone.
//
//   <TagList idList registry />
//     idList     ['not-critical', ...]: the tags of the thing, in the order they are drawn
//     registry   { id: { label, tone?, hint? } }
//                  label  the words of the badge, in English (drawn through t())
//                  tone   default | success | info | warning | error: the color of the theme it is drawn in
//                  hint   what it means, said when the pointer rests on it
//
//   tagOf(id, registry)                   the tag as drawn: { id, label, tone, hint }
//   tagCountText(rowList, tagListOf, registry, translate?)   how many rows carry each tag: "7 not critical"
import Box from '@mui/material/Box';
import Tooltip from '@mui/material/Tooltip';
import { t } from '../i18n.js';

export const tagOf = (id, registry = {}) => ({ id, tone: 'default', hint: '', ...(registry[id] ?? { label: String(id).replace(/-/g, ' ') }) });

// in the order the registry declares its tags, then those it does not know
export function tagCountText(rowList, tagListOf, registry = {}, translate = t) {
  const countById = new Map();
  for (const row of rowList) for (const id of tagListOf(row) ?? []) countById.set(id, (countById.get(id) ?? 0) + 1);
  const idList = [...Object.keys(registry).filter((id) => countById.has(id)), ...[...countById.keys()].filter((id) => !(id in registry))];
  return idList.map((id) => translate('{count} {label}', { count: countById.get(id), label: translate(tagOf(id, registry).label) })).join(', ');
}

export function TagList({ idList, registry }) {
  if (!idList?.length) return null;
  return (
    <Box component="span" sx={{ display: 'inline-flex', flexWrap: 'wrap', gap: 0.5 }}>
      {idList.map((id) => {
        const tag = tagOf(id, registry);
        const color = tag.tone === 'default' ? 'text.secondary' : `${tag.tone}.main`;
        const badge = (
          <Box component="span" data-tag={id} sx={{ px: 0.75, border: 1, borderColor: tag.tone === 'default' ? 'divider' : color, borderRadius: 1, color, fontSize: 11.5, lineHeight: '17px', whiteSpace: 'nowrap', display: 'inline-block' }}>
            {t(tag.label)}
          </Box>
        );
        return tag.hint ? <Tooltip key={id} title={t(tag.hint)} disableInteractive>{badge}</Tooltip> : <Box component="span" key={id}>{badge}</Box>;
      })}
    </Box>
  );
}
