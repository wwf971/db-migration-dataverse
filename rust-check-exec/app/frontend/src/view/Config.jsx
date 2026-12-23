// What the page shows of the config file found at launch (doc/chk_impl_exec_tool.md#the-config-file): a
// line under the head saying which folder the tool works in, and what the folder is for in its own words;
// when the file is wrong, what is wrong with it, each problem worded by its code (src/config.rs Problem),
// and that nothing runs until it is put right.
import { observer } from 'mobx-react-lite';
import Box from '@mui/material/Box';
import Typography from '@mui/material/Typography';
import ErrorOutlineOutlined from '@mui/icons-material/ErrorOutlineOutlined';
import FolderOutlined from '@mui/icons-material/FolderOutlined';
import { said, t } from '../i18n.js';
import { store } from '../store.js';
import { HeadLine } from './HeadLine.jsx';

// what is wrong with a config file, by its code: {key} a key of config.yaml, {value} what is said there,
// {detail} what a reader said (in English, put in the language shown where its form is known)
const PROBLEM_SAID = {
  'config-missing': 'The file {value} is not there.',
  'config-unreadable': 'The file config.yaml cannot be read: {detail}',
  'format-missing': 'The file config.yaml says no format: it begins with format: dmt.check-exec-config/2.',
  'format-other': 'The file config.yaml says the format {value}, not dmt.check-exec-config/2.',
  'format-before': 'The file config.yaml is written in the format {value}, of a version of the tool before. A config file now names folders (connectionFolder, planFolder, outputFolder): write it again with Prepare a folder….',
  'format-later': 'The file config.yaml is written in the format {value}, which this version of the tool does not read yet: update the tool.',
  'key-unknown': 'The key {key} is not one a config file of this tool has.',
  'key-missing': 'The key {key} is not said.',
  'path-empty': 'The key {key} names no folder.',
  'folder-absent': 'The key {key} names {value}, which is not there ({detail}).',
  'folder-is-file': 'The key {key} names {value}, which is a file: it names a folder.',
  'field-unknown': 'The key {key} is shown, fixed or hidden, not {value}.',
  'same-cell-unknown': 'The key {key} is value or equal, not {value}.',
  'auto-excel-unknown': 'The key {key} is true or false, not {value}.',
  'output-needed': 'The key outputFolderField is {value}: the output folder is then the one outputFolder names, which is not said.',
};

const ProblemLine = observer(function ProblemLine({ problem }) {
  const form = PROBLEM_SAID[problem.code];
  return (
    <Box component="li" sx={{ userSelect: 'text' }}>
      {form ? t(form, { key: problem.key, value: problem.value, detail: said(problem.detail) }) : said(problem.message)}
    </Box>
  );
});

export const ConfigBanner = observer(function ConfigBanner() {
  const config = store.config;
  // an output folder examined is any folder: the line is of the setup and of the run it makes
  if (!config || store.mode === 'examine') return null;
  if (config.state === 'wrong') {
    return (
      <HeadLine tone="error" icon={<ErrorOutlineOutlined />}>
        <Box sx={{ fontWeight: 600 }}>{t('The config file {file} cannot be used, so nothing runs. Correct it, or take it away, and start the tool again.', { file: config.file })}</Box>
        <Box component="ul" sx={{ m: 0, mt: 0.25, pl: 2.5 }}>
          {config.problemList.map((problem, index) => <ProblemLine key={index} problem={problem} />)}
        </Box>
      </HeadLine>
    );
  }
  if (store.mode !== 'setup') return null;
  return (
    <HeadLine tone="neutral" icon={<FolderOutlined />}>
      {/* what the folder is for, in its own words */}
      {config.description && <Typography component="div" sx={{ fontSize: 13, fontWeight: 600 }}>{config.description}</Typography>}
      <Box sx={{ color: 'text.secondary', userSelect: 'text' }}>{t('Working in the folder {dir} (its config.yaml names where the connections, the check plans and the results are).', { dir: config.dir })}</Box>
    </HeadLine>
  );
});
