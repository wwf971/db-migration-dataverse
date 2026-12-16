// The modes of the app as a strip at the left edge of the window, left of the side panel (doc/dmt_impl_ui.md#modes;
// the user, 2026-12-16: the switch of modes leftmost, as an editor's bar of activities): a button a mode, its mark
// alone, its name and what it is under the pointer; the mode the app is in marked by its ground and an edge at its
// left. Drawn only when the executable holds tools of more than one mode. Choosing the other reads its workspace
// and shows its tools (store.modeGo).
import { observer } from 'mobx-react-lite';
import Box from '@mui/material/Box';
import ButtonBase from '@mui/material/ButtonBase';
import Tooltip from '@mui/material/Tooltip';
import Typography from '@mui/material/Typography';
import PlayCircleOutline from '@mui/icons-material/PlayCircleOutline';
import EditNoteOutlined from '@mui/icons-material/EditNoteOutlined';
import { t } from '../i18n.js';
import { store } from '../store.js';
import { MODE } from '../tool.js';

// the mark of each mode: main runs something, input writes what a check runs
const MODE_ICON = { main: PlayCircleOutline, input: EditNoteOutlined };
export const MODE_RAIL_WIDTH = 44;

export const ModeRail = observer(function ModeRail() {
  if (store.modeList.length < 2) return null;
  return (
    <Box component="nav" role="radiogroup" aria-label={t('Mode')}
      sx={(theme) => ({ flex: 'none', width: MODE_RAIL_WIDTH, display: 'flex', flexDirection: 'column', alignItems: 'center', gap: 0.5, pt: 0.75, borderRight: 1, borderColor: 'divider',
        bgcolor: '#ebebeb', ...theme.applyStyles('dark', { bgcolor: '#0d0d0d' }) })}>
      {store.modeList.map((id) => {
        const isOn = store.mode === id;
        const Icon = MODE_ICON[id] ?? PlayCircleOutline;
        return (
          <Tooltip key={id} placement="right" disableInteractive
            title={<Box><Typography sx={{ fontSize: 12.5, fontWeight: 600 }}>{t('{mode} mode', { mode: t(MODE[id].label) })}</Typography><Typography sx={{ fontSize: 12 }}>{t(MODE[id].what)}</Typography></Box>}>
            <ButtonBase role="radio" aria-checked={isOn} aria-label={t('{mode} mode', { mode: t(MODE[id].label) })} disabled={Boolean(store.busy.mode)} onClick={() => store.modeGo(id)}
              sx={{
                position: 'relative', width: 36, height: 36, borderRadius: 1.5, color: isOn ? 'text.primary' : 'text.secondary', bgcolor: isOn ? 'action.selected' : 'transparent',
                '&:hover': { color: 'text.primary', bgcolor: isOn ? 'action.selected' : 'action.hover' },
                // the mode the app is in: an edge at its left, as an editor marks the activity shown
                '&::before': { content: '""', position: 'absolute', left: -4, top: 8, bottom: 8, width: 2, borderRadius: 1, bgcolor: isOn ? 'primary.main' : 'transparent' },
              }}>
              <Icon sx={{ fontSize: 21 }} />
            </ButtonBase>
          </Tooltip>
        );
      })}
    </Box>
  );
});
