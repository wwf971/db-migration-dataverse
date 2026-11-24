// How likely a suggested pair is (doc/dmt_impl_suggest.md#in-the-app): a small chip of a percent in
// the color of its likeliness, saying why under the pointer. A pair a person chose by hand has no
// score: the chip says so.
import Chip from '@mui/material/Chip';
import Tooltip from '@mui/material/Tooltip';
import { t } from '../i18n.js';
import { reasonTextOf, scoreColorOf, scorePercentOf } from './suggest-data.js';

export function SuggestScore({ score, reasonList }) {
  const isHand = score === null || score === undefined;
  const chip = <Chip size="small" variant="outlined" color={isHand ? 'default' : scoreColorOf(score)} label={isHand ? t('by hand') : `${scorePercentOf(score)}%`}
    sx={{ height: 19, minWidth: 46, fontSize: 11.5, fontVariantNumeric: 'tabular-nums', '& .MuiChip-label': { px: 0.75 } }} />;
  const why = reasonTextOf(reasonList, t);
  return why ? <Tooltip title={why} disableInteractive>{chip}</Tooltip> : chip;
}
