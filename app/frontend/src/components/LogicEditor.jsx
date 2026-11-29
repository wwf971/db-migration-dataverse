// A logic expression, edited (doc/dmt_impl_logic.md, components/logic-expr.js): leaves joined by groups
// (all of, any of, none of), nested as deep as needed. The editor knows the groups only; a leaf is
// drawn and edited by its owner (renderLeaf), and made by it (leafNew). The editor of a row filter
// (etl/EtlFilterEditor.jsx) and the records two lookups refer to (the rule of a check) are this one.
//
//   <LogicEditor value onChange renderLeaf leafNew leafAddLabel? emptyText? groupEmptyText? topAction? depthMax? />
//     value          the expression as edited: a group at the top (logicEditStart / logicEditEnd)
//     renderLeaf     ({ leaf, onChange(next), onRemove() }) => the row of one leaf
//     leafNew        () => a new leaf, as the owner starts one
//     leafAddLabel   the words of the button adding a leaf (Condition, Column, ...)
//     emptyText      said at the top when it holds nothing; groupEmptyText: in a group of nothing
//     topAction      more buttons at the right of the top row (what an owner adds at once: a preset)
//
// A level is told from the one above by a rule at its left and a step in, never by a box in a box.
import Box from '@mui/material/Box';
import Button from '@mui/material/Button';
import IconButton from '@mui/material/IconButton';
import Stack from '@mui/material/Stack';
import ToggleButton from '@mui/material/ToggleButton';
import ToggleButtonGroup from '@mui/material/ToggleButtonGroup';
import Tooltip from '@mui/material/Tooltip';
import Typography from '@mui/material/Typography';
import AddOutlined from '@mui/icons-material/AddOutlined';
import CloseOutlined from '@mui/icons-material/CloseOutlined';
import { t } from '../i18n.js';
import { LOGIC_HINT, LOGIC_LABEL, LOGIC_OP_LIST, logicIsGroup } from './logic-expr.js';

export function LogicEditor({ value, onChange, renderLeaf, leafNew, leafAddLabel = 'Condition', emptyText = 'Nothing yet: it always holds.', groupEmptyText = 'An empty group always holds.', topAction = null, depthMax = 6 }) {
  const option = { renderLeaf, leafNew, leafAddLabel, emptyText, groupEmptyText, depthMax };
  return <LogicGroup node={value} onChange={onChange} option={option} depth={0} topAction={topAction} />;
}

function LogicGroup({ node, onChange, onRemove, option, depth, topAction = null }) {
  const itemList = node.itemList ?? [];
  const itemSet = (index, item) => onChange({ ...node, itemList: itemList.map((one, at) => (at === index ? item : one)) });
  const itemRemove = (index) => onChange({ ...node, itemList: itemList.filter((_, at) => at !== index) });
  const itemAdd = (item) => onChange({ ...node, itemList: [...itemList, item] });
  return (
    <Box>
      <Stack direction="row" spacing={1} sx={{ alignItems: 'center', flexWrap: 'wrap', rowGap: 0.5, minHeight: 30 }}>
        <ToggleButtonGroup exclusive size="small" value={node.op} onChange={(event, op) => op && onChange({ ...node, op })} aria-label={t('How the items are joined')}>
          {LOGIC_OP_LIST.map((op) => (
            <ToggleButton key={op} value={op} title={t(LOGIC_HINT[op])} sx={{ textTransform: 'none', px: 1.25, py: 0.125, fontSize: 12.5 }}>{t(LOGIC_LABEL[op])}</ToggleButton>
          ))}
        </ToggleButtonGroup>
        <Button size="small" startIcon={<AddOutlined />} onClick={() => itemAdd(option.leafNew())}>{t(option.leafAddLabel)}</Button>
        {depth < option.depthMax && <Button size="small" startIcon={<AddOutlined />} onClick={() => itemAdd({ op: node.op === 'and' ? 'or' : 'and', itemList: [option.leafNew()] })}>{t('Group')}</Button>}
        {topAction}
        {itemList.length === 0 && <Typography variant="body2" color="text.secondary">{t(depth === 0 ? option.emptyText : option.groupEmptyText)}</Typography>}
        <Box sx={{ flex: 1 }} />
        {onRemove && <Tooltip title={t('Remove the group')} disableInteractive><IconButton size="small" aria-label={t('Remove the group')} onClick={onRemove}><CloseOutlined sx={{ fontSize: 16 }} /></IconButton></Tooltip>}
      </Stack>
      {itemList.length > 0 && (
        <Stack spacing={0.75} sx={{ mt: 0.75, ml: 0.75, pl: 1.5, borderLeft: 2, borderColor: 'divider' }}>
          {itemList.map((item, index) => (logicIsGroup(item)
            ? <LogicGroup key={index} node={item} onChange={(next) => itemSet(index, next)} onRemove={() => itemRemove(index)} option={option} depth={depth + 1} />
            : <Box key={index}>{option.renderLeaf({ leaf: item, onChange: (next) => itemSet(index, next), onRemove: () => itemRemove(index) })}</Box>))}
        </Stack>
      )}
    </Box>
  );
}
