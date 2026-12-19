// The tools and modes of the app as a strip at the left edge of the window, left of the side panel
// (doc/dmt_impl_ui.md#modes): a button per tool held by the build target, its icon alone, its name and
// description under the pointer; the tool the app is in marked by its background and an edge at its left; a line
// between the tools of one mode and those of the other. Choosing a tool of the other mode reads its workspace
// (store.modeGo); each tool is shown where the reader left it.
// Drawn only when the executable holds more than one tool.
import { Fragment } from 'react';
import { observer } from 'mobx-react-lite';
import Box from '@mui/material/Box';
import ButtonBase from '@mui/material/ButtonBase';
import Divider from '@mui/material/Divider';
import Tooltip from '@mui/material/Tooltip';
import Typography from '@mui/material/Typography';
import EditNoteOutlined from '@mui/icons-material/EditNoteOutlined';
import { CARD_ICON_BY_NAME } from '@react-doc/package/cloud-dev-vis/comp-mdx/card-diagram/CompactCard.jsx';
import { t } from '../i18n.js';
import { store } from '../store.js';
import { target } from '../target.js';
import { TOOL, modeOfTool } from '../tool.js';

export const MODE_RAIL_WIDTH = 44;

export const ModeRail = observer(function ModeRail() {
  if (target.toolList.length < 2) return null;
  const onSelect = (id) => {
    const mode = modeOfTool(id);
    if (mode === store.mode) store.toolGo(id);
    else store.modeGo(mode, id);
  };
  return (
    <Box component="nav" role="tablist" aria-label={t('Tool')}
      sx={(theme) => ({ flex: 'none', width: MODE_RAIL_WIDTH, display: 'flex', flexDirection: 'column', alignItems: 'center', gap: 0.5, pt: 0.75, borderRight: 1, borderColor: 'divider',
        bgcolor: '#ebebeb', ...theme.applyStyles('dark', { bgcolor: '#0d0d0d' }) })}>
      {target.toolList.map((id, index) => {
        const tool = TOOL[id];
        const mode = modeOfTool(id);
        const prevMode = index > 0 ? modeOfTool(target.toolList[index - 1]) : mode;
        const isOn = store.tool === id && store.mode === mode;
        const Icon = CARD_ICON_BY_NAME[tool.icon];
        return (
          <Fragment key={id}>
            {index > 0 && mode !== prevMode && <Divider flexItem sx={{ mx: 1, my: 0.25 }} />}
            <Tooltip placement="right" disableInteractive
              title={<Box><Typography sx={{ fontSize: 12.5, fontWeight: 600 }}>{t(tool.label)}</Typography><Typography sx={{ fontSize: 12 }}>{t(tool.what)}</Typography></Box>}>
              <ButtonBase role="tab" aria-selected={isOn} aria-label={t(tool.label)} disabled={Boolean(store.busy.mode)} onClick={() => onSelect(id)}
                sx={{
                  position: 'relative', width: 36, height: 36, borderRadius: 1.5, color: isOn ? 'text.primary' : 'text.secondary', bgcolor: isOn ? 'action.selected' : 'transparent',
                  '&:hover': { color: 'text.primary', bgcolor: isOn ? 'action.selected' : 'action.hover' },
                  '&::before': { content: '""', position: 'absolute', left: -4, top: 8, bottom: 8, width: 2, borderRadius: 1, bgcolor: isOn ? 'primary.main' : 'transparent' },
                }}>
                {/* a tool that writes a note of what another runs: a pen; every other its own icon */}
                {mode === 'input' || !Icon ? <EditNoteOutlined sx={{ fontSize: 21 }} /> : <Icon size={18} aria-hidden="true" />}
              </ButtonBase>
            </Tooltip>
          </Fragment>
        );
      })}
    </Box>
  );
});
