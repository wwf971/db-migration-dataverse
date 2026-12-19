// The form of a column compared through steps (doc/chk_impl_pipeline.md#edited): its comparisons, each a block read from
// top to bottom as the sentence it is: the value of the source through its steps, the test, the value of the target
// through its own. One comparison stands alone, of the rule's own two columns; another is added beside it, joined by
// all of / any of / not (the general LogicEditor), each then choosing its columns.
//
//   <PipelineFields rule onChange(rule, isTyped) columnOf columnListOf tableOf choiceOf? only? />
//     columnListOf(side)         the columns of the table of a side;  columnOf(side, logical)  one of them
//     tableOf(side, logical)     a table a lookup refers to: { name, columnList }, null while it is read, { error }
//     only       { side, index?, leaf? }: the steps of one side of one comparison alone (the card of a step in a scene)
import Box from '@mui/material/Box';
import Button from '@mui/material/Button';
import Chip from '@mui/material/Chip';
import IconButton from '@mui/material/IconButton';
import Stack from '@mui/material/Stack';
import Tooltip from '@mui/material/Tooltip';
import Typography from '@mui/material/Typography';
import AddOutlined from '@mui/icons-material/AddOutlined';
import CloseOutlined from '@mui/icons-material/CloseOutlined';
import { SelectField } from '@wwf971/react-comp-misc/mui';
import { LogicEditor } from '@wwf971/react-comp-misc/mui/LogicEditor.jsx';
import { logicEditStart, logicIsGroup, logicLeafList, logicMap } from '@wwf971/react-comp-misc/mui/logic-expr.js';
import { EtlStepEditor } from '../etl/EtlStepEditor.jsx';
import { ETL_TYPE_CLASS_LIST, stepWalk } from '../etl/etl-op.js';
import { typeLabelOf } from '../graph/mig-map-scenes.js';
import { t } from '../i18n.js';
import { AS_LABEL, AS_LIST, TEST_LABEL, TEST_LIST, comparisonClass, comparisonIsDoubtful, pipelineRuleOf, pipelineTreeOf, stepKeyOf } from './check-pipeline.js';

const classLabel = (id) => t(ETL_TYPE_CLASS_LIST.find((one) => one.id === id)?.label ?? '');
const columnLabel = (column) => `${column.logical} · ${column.name || column.logical} · ${t(typeLabelOf(column.type))}`;
// the two values read as their types call for: the choice nothing is written for
const BY_TYPE = 'by-type';
const SIDE_COLOR = { source: 'info.main', target: 'success.main' };

// a side of a comparison: what it is, its column (chosen here when the comparison has columns of its own), its steps
function ComparisonSide({ side, leaf, onChange, columnOf, columnListOf, tableOf, isColumnChosen, markIndex = -1 }) {
  const logical = leaf[side];
  const column = logical ? columnOf(side, logical) : null;
  const stepList = leaf[stepKeyOf(side)] ?? [];
  const isConstant = side === 'source' && !logical;
  return (
    <Box sx={{ borderLeft: 3, borderColor: SIDE_COLOR[side], pl: 1.25 }}>
      <Stack direction="row" spacing={1} sx={{ alignItems: 'center', minHeight: 30, mb: 0.5 }}>
        <Typography variant="subtitle2" sx={{ flex: 'none' }}>{t(side === 'source' ? 'Source value' : 'Target value')}</Typography>
        {isColumnChosen
          ? <SelectField isCompact label={t(side === 'source' ? 'Column of the source' : 'Column of the target')} value={logical ?? ''} onChange={(next) => onChange({ ...leaf, [side]: next, [stepKeyOf(side)]: [] })} sx={{ flex: 1, minWidth: 0 }}
            optionList={columnListOf(side).map((one) => ({ value: one.logical, label: columnLabel(one) }))} />
          : <Typography variant="body2" color="text.secondary" noWrap>{isConstant ? t('a constant, from its first step') : column ? columnLabel(column) : logical || t('choose the column of the target above')}</Typography>}
      </Stack>
      <EtlStepEditor value={stepList} onChange={(next) => onChange({ ...leaf, [stepKeyOf(side)]: next }, true)} column={column} tableOf={(one) => tableOf(side, one)} isComparison markIndex={markIndex}
        empty={isConstant ? 'The value the target must hold: add the step Always a value.' : 'No step: the value as it is.'} />
    </Box>
  );
}

// the test between the two values, and what they are read as before it
function ComparisonTest({ leaf, onChange, columnOf, tableOf }) {
  const endOf = (side) => {
    const walk = stepWalk(leaf[stepKeyOf(side)], leaf[side] ? columnOf(side, leaf[side]) : null, (one) => tableOf(side, one));
    return walk[walk.length - 1];
  };
  const [source, target] = [endOf('source'), endOf('target')];
  const test = leaf.test ?? 'same';
  const automatic = comparisonClass(source, target, { test });
  const isDoubtful = comparisonIsDoubtful(source, target, leaf);
  const isTwoTypes = test === 'same' && source.typeClass && target.typeClass && source.typeClass !== target.typeClass;
  return (
    <Box>
      <Stack direction="row" spacing={1} sx={{ alignItems: 'center', flexWrap: 'wrap', rowGap: 0.75 }}>
        <SelectField isCompact label={t('Tested as')} value={test} onChange={(next) => onChange({ ...leaf, test: next === 'same' ? undefined : next })} sx={{ width: 210 }}
          optionList={TEST_LIST.map((one) => ({ value: one, label: t(TEST_LABEL[one]) }))} />
        {test === 'same' && <SelectField isCompact label={t('The two values are read')} value={leaf.as || BY_TYPE} onChange={(next) => onChange({ ...leaf, as: next === BY_TYPE ? undefined : next })} sx={{ width: 330 }}
          optionList={[{ value: BY_TYPE, label: automatic ? t('By their types: {how}', { how: t(AS_LABEL[automatic]) }) : t('By their types') }, ...AS_LIST.map((one) => ({ value: one, label: t(AS_LABEL[one]) }))]} />}
        {isTwoTypes && <Tooltip title={t('The two sides are of different types: both are read as one type first, so a text 10.0 is the number 10.')}>
          <Chip size="small" variant="outlined" color={isDoubtful ? 'warning' : 'info'} label={`${classLabel(source.typeClass)} ＝ ${classLabel(target.typeClass)}`} sx={{ height: 22 }} /></Tooltip>}
      </Stack>
      {isDoubtful && <Typography variant="caption" component="div" color="warning.main" sx={{ mt: 0.5 }}>{t('Nothing joins these two types: they may never be the same. Add a step bringing one to the type of the other.')}</Typography>}
    </Box>
  );
}

function Comparison({ leaf, onChange, onRemove, isColumnChosen, ...more }) {
  return (
    <Box sx={{ border: 1, borderColor: 'divider', borderRadius: 1.5, p: 1.25, position: 'relative' }}>
      {onRemove && <Tooltip title={t('Remove the comparison')} disableInteractive><IconButton size="small" aria-label={t('Remove the comparison')} onClick={onRemove} sx={{ position: 'absolute', top: 6, right: 6, zIndex: 1 }}><CloseOutlined sx={{ fontSize: 16 }} /></IconButton></Tooltip>}
      <Stack spacing={1.25}>
        <Box sx={{ pr: onRemove ? 4 : 0 }}><ComparisonSide side="source" leaf={leaf} onChange={onChange} isColumnChosen={isColumnChosen} {...more} /></Box>
        <ComparisonTest leaf={leaf} onChange={onChange} {...more} />
        <ComparisonSide side="target" leaf={leaf} onChange={onChange} isColumnChosen={isColumnChosen} {...more} />
      </Stack>
    </Box>
  );
}

export function PipelineFields({ rule, onChange, only = null, ...more }) {
  const tree = pipelineTreeOf(rule);
  const isMany = logicIsGroup(tree);
  const leafList = logicLeafList(tree);
  const set = (next, isTyped = false) => onChange(pipelineRuleOf(rule, next), isTyped);
  const leafNew = () => ({ source: rule.source, target: rule.target });
  if (only) {
    const at = only.leaf ?? 0;
    const leaf = leafList[at] ?? { source: rule.source, target: rule.target };
    const leafSet = (next, isTyped) => {
      let index = -1;
      set(isMany ? logicMap(tree, (one) => { index += 1; return index === at ? next : one; }) : next, isTyped);
    };
    return <ComparisonSide side={only.side ?? 'source'} leaf={leaf} onChange={leafSet} isColumnChosen={isMany} markIndex={only.index ?? -1} {...more} />;
  }
  if (!isMany) {
    const leaf = { ...tree, source: rule.source, target: rule.target };
    return (
      <Stack spacing={1}>
        <Comparison leaf={leaf} onChange={set} {...more} />
        {rule.source && rule.target && (
          <Stack direction="row" spacing={1} sx={{ alignItems: 'center', flexWrap: 'wrap', rowGap: 0.5 }}>
            <Button size="small" startIcon={<AddOutlined />} onClick={() => set({ op: 'and', itemList: [leaf, leafNew()] })}>{t('Another, both to hold (AND)')}</Button>
            <Button size="small" startIcon={<AddOutlined />} onClick={() => set({ op: 'or', itemList: [leaf, leafNew()] })}>{t('Another, either enough (OR)')}</Button>
          </Stack>
        )}
      </Stack>
    );
  }
  return (
    <LogicEditor value={logicEditStart(tree)} onChange={set} leafNew={leafNew} leafAddLabel="A comparison" emptyText="No comparison yet." groupEmptyText="An empty group always holds."
      renderLeaf={({ leaf, onChange: leafSet, onRemove }) => <Comparison leaf={leaf} onChange={leafSet} onRemove={onRemove} isColumnChosen {...more} />} />
  );
}
