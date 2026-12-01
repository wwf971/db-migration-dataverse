// The Material UI theme of the app (doc/dmt_impl_ui.md#look): every view is made of MUI components,
// and this theme gives them the look of react-doc: the neutral colors of fumadocs, the Geist font,
// dense controls, thin outlines. Light and dark follow the system.
import { createTheme } from '@mui/material/styles';

const FONT = "'Geist Variable', -apple-system, BlinkMacSystemFont, 'Hiragino Sans', 'Yu Gothic UI', 'Noto Sans JP', sans-serif";

export const CONTROL_HEIGHT = 32;

export const theme = createTheme({
  cssVariables: { colorSchemeSelector: 'media' },
  colorSchemes: {
    light: {
      palette: {
        primary: { main: '#171717', contrastText: '#fafafa' },
        background: { default: '#f5f5f5', paper: '#fcfcfc' },
        text: { primary: '#0a0a0a', secondary: '#737373' },
        divider: 'rgba(204, 204, 204, 0.6)',
        info: { main: '#2b7fff' },
        success: { main: '#00a63e' },
        warning: { main: '#e17100' },
        error: { main: '#e7000b' },
      },
    },
    dark: {
      palette: {
        primary: { main: '#fafafa', contrastText: '#171717' },
        background: { default: '#121212', paper: '#181818' },
        text: { primary: '#ebebeb', secondary: 'rgba(179, 179, 179, 0.85)' },
        divider: 'rgba(102, 102, 102, 0.3)',
      },
    },
  },
  typography: {
    fontFamily: FONT,
    fontSize: 13,
    h4: { fontSize: '1.75rem', fontWeight: 600, letterSpacing: '-0.01em', lineHeight: 1.25 },
    h6: { fontSize: '1.15rem', fontWeight: 600 },
    subtitle2: { fontWeight: 600 },
    button: { textTransform: 'none', fontWeight: 500 },
  },
  shape: { borderRadius: 6 },
  components: {
    // a Stack spaces what it holds by gaps, never by a margin on each item: a row that wraps starts its
    // next line where the first starts (with margins, a wrapped item keeps the margin it had beside another)
    MuiStack: { defaultProps: { useFlexGap: true } },
    // a field and a button have one height (CONTROL_HEIGHT), so they stand on one line wherever they meet
    MuiButton: { defaultProps: { size: 'small', variant: 'outlined', disableElevation: true }, styleOverrides: { root: { whiteSpace: 'nowrap' }, sizeSmall: { height: CONTROL_HEIGHT, paddingTop: 0, paddingBottom: 0 } } },
    MuiTextField: { defaultProps: { size: 'small', fullWidth: true } },
    MuiOutlinedInput: { styleOverrides: {
      root: ({ ownerState }) => (ownerState.size === 'small' && !ownerState.multiline ? { minHeight: CONTROL_HEIGHT, fontSize: 13.5 } : {}),
      // a field with a mark before its words (a search) leaves the room before the words to the mark
      input: ({ ownerState }) => (ownerState.size === 'small' && !ownerState.multiline ? { boxSizing: 'border-box', height: CONTROL_HEIGHT, padding: ownerState.startAdornment ? '0 12px 0 0' : '0 12px' } : {}),
    } },
    MuiInputLabel: { styleOverrides: {
      root: ({ ownerState }) => (ownerState.size === 'small' && ownerState.variant === 'outlined' ? { fontSize: 13.5, ...(ownerState.shrink ? {} : { transform: `translate(12px, ${(CONTROL_HEIGHT - 19.4) / 2}px) scale(1)` }) } : {}),
    } },
    MuiAutocomplete: { styleOverrides: { inputRoot: { paddingTop: '0 !important', paddingBottom: '0 !important' }, input: { height: `${CONTROL_HEIGHT}px !important`, paddingTop: '0 !important', paddingBottom: '0 !important' } } },
    MuiSelect: { styleOverrides: { select: { display: 'flex', alignItems: 'center' } } },
    MuiChip: { defaultProps: { size: 'small', variant: 'outlined' }, styleOverrides: { root: { fontWeight: 500 } } },
    MuiTable: { defaultProps: { size: 'small' } },
    MuiTableCell: { styleOverrides: { sizeSmall: { padding: '6px 12px' }, head: ({ theme: t }) => ({ color: (t.vars || t).palette.text.secondary, fontWeight: 500, whiteSpace: 'nowrap' }) } },
    MuiCard: { defaultProps: { variant: 'outlined' } },
    MuiCardContent: { styleOverrides: { root: { padding: '10px 16px 14px', '&:last-child': { paddingBottom: 14 } } } },
    MuiLinearProgress: { styleOverrides: { root: { height: 6, borderRadius: 3 }, bar: { borderRadius: 3 } } },
    MuiListItemButton: { styleOverrides: { root: { borderRadius: 6 } } },
    MuiListItemIcon: { styleOverrides: { root: { minWidth: 30 } } },
    MuiAlert: { defaultProps: { variant: 'outlined' } },
    MuiDialog: { styleOverrides: { paper: { outline: 'none' }, container: { outline: 'none' } } },
    MuiDialogTitle: { styleOverrides: { root: { fontSize: '1.15rem', fontWeight: 600 } } },
  },
});
