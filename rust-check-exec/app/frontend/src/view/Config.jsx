// What the page shows of the config folder found at launch (doc/chk_impl_exec_tool.md#the-config-folder):
// a line under the head while the setup is fixed by it, saying which folder and what it fixes (in the setup
// and in a run made of it); when the folder is wrong, what is wrong with it, each problem worded by its code
// (src/config.rs Problem), and that nothing runs until it is put right. The controls it fixes are greyed out
// where they stand, saying why (store.fixedWhy).
import { observer } from 'mobx-react-lite';
import Box from '@mui/material/Box';
import Typography from '@mui/material/Typography';
import ErrorOutlineOutlined from '@mui/icons-material/ErrorOutlineOutlined';
import LockOutlined from '@mui/icons-material/LockOutlined';
import { said, t } from '../i18n.js';
import { store } from '../store.js';
import { HeadLine } from './HeadLine.jsx';

// what is wrong with a config folder, by its code: {key} a key of config.yaml, {value} what is said there,
// {detail} what the reader of a file it names said (in English, put in the language shown where its form is known)
const PROBLEM_SAID = {
  'folder-missing': 'The folder is not there.',
  'config-missing': 'The folder holds no config.yaml.',
  'config-unreadable': 'The file config.yaml cannot be read: {detail}',
  'format-missing': 'The file config.yaml says no format: it begins with format: dmt.check-exec-config/1.',
  'format-other': 'The file config.yaml says the format {value}, not dmt.check-exec-config/1.',
  'format-later': 'The file config.yaml is written in the format {value}, which this version of the tool does not read yet: update the tool.',
  'key-unknown': 'The key {key} is not one a config file of this tool has.',
  'key-missing': 'The key {key} is not said.',
  'mode-unknown': 'The mode {value} is not one this tool knows (fixed-run).',
  'plan-shape': 'The key plan is a mapping: its file, and which plan and which version of it (id, version).',
  'version-wrong': 'The key {key} is the number of a version (1, 2, …), not {value}.',
  'connection-shape': 'The key {key} is the word demonstration, or the connection files of the source and of the target.',
  'path-outside': 'The key {key} names {value}: a file of the config folder is named by its path inside the folder.',
  'path-missing': 'The key {key} names {value}, which is not in the config folder.',
  'demo-absent': 'The key {key} says demonstration, and this build of the tool has no demonstration.',
  'plan-unread': 'The plan file {value} could not be read: {detail}',
  'plan-which': 'The plan file holds several plans: plan.id says which one is run ({value}).',
  'plan-absent': 'The plan file holds no plan {value} (plan.id).',
  'plan-unchosen': 'The plan could not be chosen: {detail}',
  'connection-unread': 'The connection file {value} ({key}) could not be read: {detail}',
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
        <Box sx={{ fontWeight: 600 }}>{t('The config folder {dir} cannot be used, so nothing runs. Correct it, or take it away, and start the tool again.', { dir: config.dir })}</Box>
        <Box component="ul" sx={{ m: 0, mt: 0.25, pl: 2.5 }}>
          {config.problemList.map((problem, index) => <ProblemLine key={index} problem={problem} />)}
        </Box>
      </HeadLine>
    );
  }
  return (
    <HeadLine tone="neutral" icon={<LockOutlined />}>
      {/* what the folder is for, in its own words: in the setup, where it is chosen to be run */}
      {config.description && store.mode === 'setup' && <Typography component="div" sx={{ fontSize: 13, fontWeight: 600 }}>{config.description}</Typography>}
      <Box sx={{ color: 'text.secondary' }}>
        {store.mode === 'run'
          ? t('The setup is fixed by the config folder {dir}: this run is written into a new folder of it.', { dir: config.dir })
          : t('The setup is fixed by the config folder {dir}: the plan and the connections it names are filled in and cannot be changed. Each Start writes a new folder there, named by the time it starts.', { dir: config.dir })}
      </Box>
    </HeadLine>
  );
});
