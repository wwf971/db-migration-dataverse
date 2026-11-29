// The modes a page of a resource is shown in, at its top right (doc/dmt_impl_ui.md#a-page-in-two-modes):
// general purpose. Its overview, a canvas of scenes of the resource filling the page, and its details, its
// sections; the page remembers the mode (an entry of the remembered shape), the same for every resource
// of its kind. The page of a database and the page of a check plan have it.
//
//   <PageModeSwitch value onChange label modeList />
//   modeList   [{ value, label, icon, tip }]: each a button with its icon and its words; tip what it shows
//   label      what the switch is about, for a screen reader (How the database is shown)
import ToggleButton from '@mui/material/ToggleButton';
import ToggleButtonGroup from '@mui/material/ToggleButtonGroup';
import HubOutlined from '@mui/icons-material/HubOutlined';
import ViewAgendaOutlined from '@mui/icons-material/ViewAgendaOutlined';
import { t } from '../i18n.js';

// the two modes of a page, with what each shows of the resource said by its page
export const pageModeListOf = (overviewTip, detailTip) => [
  { value: 'overview', label: 'Overview', icon: HubOutlined, tip: overviewTip },
  { value: 'detail', label: 'Details', icon: ViewAgendaOutlined, tip: detailTip },
];

export function PageModeSwitch({ value, onChange, label, modeList }) {
  return (
    <ToggleButtonGroup exclusive size="small" value={value} onChange={(event, next) => { if (next) onChange(next); }} aria-label={t(label)}>
      {modeList.map(({ value: one, label: words, icon: Icon, tip }) => (
        <ToggleButton key={one} value={one} title={t(tip)} sx={{ px: 1.25, py: 0.375, gap: 0.75, textTransform: 'none', fontSize: 13 }}><Icon sx={{ fontSize: 17 }} />{t(words)}</ToggleButton>
      ))}
    </ToggleButtonGroup>
  );
}
