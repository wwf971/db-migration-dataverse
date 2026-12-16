// A line under the head of the window saying what the page shown is, on every face it holds for: the
// setup fixed by a config folder (Config.jsx), the demonstration (Demo.jsx). Its words and its action are
// the caller's; tone: info (blue), neutral (grey), error (red).
import { observer } from 'mobx-react-lite';
import Box from '@mui/material/Box';
import { alpha } from '@mui/material/styles';

export const HeadLine = observer(function HeadLine({ tone = 'info', icon, children, action }) {
  const color = tone === 'neutral' ? null : tone;
  return (
    <Box role="status"
      sx={{
        flex: 'none', display: 'flex', alignItems: 'flex-start', gap: 1.25, px: 2, py: 0.75, borderBottom: 1, fontSize: 13,
        bgcolor: (theme) => (color ? alpha(theme.palette[color].main, 0.1) : theme.palette.action.hover),
        color: color ? `${color}.dark` : 'text.primary',
        borderColor: (theme) => (color ? alpha(theme.palette[color].main, 0.3) : theme.palette.divider),
      }}>
      <Box sx={{ flex: 'none', display: 'flex', mt: '1px', '& svg': { fontSize: 18 } }}>{icon}</Box>
      <Box sx={{ flex: 1, minWidth: 0, overflowWrap: 'anywhere' }}>{children}</Box>
      {action && <Box sx={{ flex: 'none', mt: '-2px', mb: '-2px' }}>{action}</Box>}
    </Box>
  );
});
