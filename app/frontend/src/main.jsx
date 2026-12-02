// the styles of the canvas library first: the cards of the diagrams restyle its handles
import '@xyflow/react/dist/style.css';
import { createRoot } from 'react-dom/client';
import { configure } from 'mobx';
import '@fontsource-variable/geist';
import CssBaseline from '@mui/material/CssBaseline';
import { ThemeProvider } from '@mui/material/styles';
import { App } from './App.jsx';
// what the components of the kit take from this app, given before anything is drawn
import './kit-host.js';
import { tMissingList } from './i18n.js';
import { theme } from '@wwf971/react-comp-misc/mui/theme.js';

// the stores of the diagrams change their state outside actions, as a doc page lets them
configure({ enforceActions: 'never' });

// a doc page says it is dark with a class on the document, which the styles of the diagrams read;
// here the system says it
const darkQuery = window.matchMedia('(prefers-color-scheme: dark)');
const darkApply = () => document.documentElement.classList.toggle('dark', darkQuery.matches);
darkApply();
darkQuery.addEventListener('change', darkApply);

// the texts drawn so far that the language shown has no wording for (i18n.js): for whoever adds one
window.dmtTextMissing = tMissingList;

createRoot(document.getElementById('root')).render(
  <ThemeProvider theme={theme}>
    <CssBaseline enableColorScheme />
    <App />
  </ThemeProvider>,
);
