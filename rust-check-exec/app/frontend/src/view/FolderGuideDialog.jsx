// A folder for the tool prepared, step by step (doc/chk_impl_exec_tool.md#a-folder-prepared): where it is,
// what its three folders are called (the connections, the check plans, the results), how the first page
// shows the output folder and what an Excel workbook says of a cell with nothing wrong, then a review. The
// core makes the folders and writes config.yaml with every key said above it (folder/create); only the tool
// itself is then missing from the folder. Once made: shown where it lies, or worked in at once.
import { useState } from 'react';
import { observer } from 'mobx-react-lite';
import Alert from '@mui/material/Alert';
import Box from '@mui/material/Box';
import TextField from '@mui/material/TextField';
import Typography from '@mui/material/Typography';
import CreateNewFolderOutlined from '@mui/icons-material/CreateNewFolderOutlined';
import { ActionButton, FormDialog, KeyValue } from '@wwf971/react-comp-misc/mui';
import { ChoiceCards, StepDialog } from '@wwf971/react-comp-misc/mui/StepDialog.jsx';
import { folderPick, isWindow, pathReveal } from '../api.js';
import { language, t } from '../i18n.js';
import { configOpen, folderCreate, store } from '../store.js';

// the names the folders start with, in the language shown
const NAME_START = {
  ja: { connectionFolder: '01.コネクション', planFolder: '02.検証計画', outputFolder: '03.アウトプット' },
  en: { connectionFolder: '01.connection', planFolder: '02.check-plan', outputFolder: '03.output' },
};
const FOLDER_LIST = [
  { key: 'connectionFolder', label: 'Folder of the connections', said: 'The connection files (yaml) are put here; a connection made in the tool is saved here.' },
  { key: 'planFolder', label: 'Folder of the check plans', said: 'The check plan files (yaml) the app writes are put here.' },
  { key: 'outputFolder', label: 'Folder of the results', said: 'A folder a plan, a new folder a run, named by the time it starts.' },
];
const nameProblem = (name) => (!name.trim() ? 'Give the folder a name.' : /[<>:"|?*]/.test(name) ? 'A folder name holds none of < > : " | ? *' : '');

export const FolderGuideDialog = observer(function FolderGuideDialog() {
  const [dir, setDir] = useState('');
  const [description, setDescription] = useState('');
  const [name, setName] = useState(() => ({ ...(NAME_START[language.id] ?? NAME_START.en) }));
  const [outputFolderField, setOutputFolderField] = useState('shown');
  const [excelSameCell, setExcelSameCell] = useState('value');
  const choose = async () => {
    const path = await folderPick({ title: t('The folder to prepare') });
    if (path) setDir(path);
  };
  const nameWhy = FOLDER_LIST.map((one) => nameProblem(name[one.key])).find(Boolean);
  const isSame = new Set(FOLDER_LIST.map((one) => name[one.key].trim())).size < FOLDER_LIST.length && name.outputFolder.trim() !== '' && [name.connectionFolder, name.planFolder].includes(name.outputFolder);
  const stepList = [
    {
      id: 'where', label: t('Where'), title: t('Which folder is prepared?'), isReady: Boolean(dir.trim()), why: t('Say the folder.'),
      lead: t('A folder the tool is put into: one that is empty, or not there yet. It then holds everything a check needs, and is copied to another machine as it is.'),
      body: (
        <Box sx={{ display: 'flex', flexDirection: 'column', gap: 1.5 }}>
          <Box sx={{ display: 'flex', gap: 1, alignItems: 'center' }}>
            <TextField label={t('Folder')} value={dir} onChange={(event) => setDir(event.target.value)} spellCheck={false} autoFocus placeholder="D:\\tools\\migration-check" />
            {isWindow && <ActionButton onClick={choose} sx={{ flex: 'none' }}>Choose…</ActionButton>}
          </Box>
          <TextField label={t('What it is for (shown on the first page; may be left empty)')} value={description} onChange={(event) => setDescription(event.target.value)} />
        </Box>
      ),
    },
    {
      id: 'folders', label: t('Folders'), title: t('What are its three folders called?'), isReady: !nameWhy && !isSame, why: nameWhy ? t(nameWhy) : t('The results have a folder of their own.'),
      lead: t('Each is a folder inside it (a name, or a path as sub/folder), or a whole path elsewhere. They are changed later in its config.yaml.'),
      body: (
        <Box sx={{ display: 'flex', flexDirection: 'column', gap: 1.5 }}>
          {FOLDER_LIST.map((one) => (
            <TextField key={one.key} label={t(one.label)} value={name[one.key]} helperText={t(one.said)} spellCheck={false}
              onChange={(event) => setName((before) => ({ ...before, [one.key]: event.target.value }))} />
          ))}
        </Box>
      ),
    },
    {
      id: 'option', label: t('Options'), title: t('How is the output folder shown, and what does a workbook say?'), isReady: true,
      lead: t('What whoever runs the check sees and may change. Both are keys of its config.yaml.'),
      body: (
        <Box sx={{ display: 'flex', flexDirection: 'column', gap: 2 }}>
          <ChoiceCards value={outputFolderField} onChange={setOutputFolderField} columnCount={3} label={t('The output folder on the first page')} optionList={[
            { value: 'shown', label: t('Shown'), description: t('Filled in with the folder of the results; another may be chosen for a run.') },
            { value: 'fixed', label: t('Fixed'), description: t('Shown, and not changed: every run is written there.') },
            { value: 'hidden', label: t('Hidden'), description: t('Not shown at all: every run is written there.') },
          ]} />
          <ChoiceCards value={excelSameCell} onChange={setExcelSameCell} label={t('A cell with nothing wrong, in an Excel workbook exported')} optionList={[
            { value: 'value', label: t('Its value'), description: t('What the cell holds, as the run kept it. Chosen again at each export.') },
            { value: 'equal', label: t('＝'), description: t('An equal sign, whatever it holds: only what differs stands out.') },
          ]} />
        </Box>
      ),
    },
    {
      id: 'review', label: t('Review'), title: t('Prepare this folder?'), isReady: true,
      lead: t('Its folders are made and its config.yaml is written. Nothing that is there is replaced.'),
      body: (
        <Box sx={{ display: 'flex', flexDirection: 'column', gap: 1.5 }}>
          <KeyValue item={[
            [t('Folder'), dir],
            description.trim() && [t('What it is for'), description],
            ['config.yaml', t('names the three folders, and the two options')],
            ...FOLDER_LIST.map((one) => [t(one.label), name[one.key]]),
            [t('The output folder on the first page'), t({ shown: 'Shown', fixed: 'Fixed', hidden: 'Hidden' }[outputFolderField])],
            [t('A cell with nothing wrong'), t(excelSameCell === 'value' ? 'Its value' : '＝')],
          ]} />
          <Alert severity="info" sx={{ py: 0 }}>{t('Then: put MigrationCheckExec into the folder, the connection files and the check plan files into their folders. The tool lists them when it is started from there.')}</Alert>
        </Box>
      ),
    },
  ];
  const finish = async () => {
    const made = await folderCreate({ dir: dir.trim(), description: description.trim(), ...Object.fromEntries(FOLDER_LIST.map((one) => [one.key, name[one.key].trim()])), outputFolderField, excelSameCell });
    if (made) store.dialogOpen('folder-made', { made });
  };
  return <StepDialog title={t('Prepare a folder for the tool')} stepList={stepList} finishLabel={t('Prepare the folder')} finishIcon={<CreateNewFolderOutlined />} busyKey="folder-create" onFinish={finish} onClose={() => store.dialogClose()} />;
});

// the folder made: what it holds, shown where it lies, or worked in at once
export const FolderMadeDialog = observer(function FolderMadeDialog({ made }) {
  const open = async () => {
    const setup = await configOpen(made.dir);
    if (setup) store.dialogClose();
  };
  return (
    <FormDialog title={t('The folder is prepared')} actionLabel="Work in it now" busyKey="config" onAction={open} onClose={() => store.dialogClose()}
      lead={t('It lacks only the tool itself: put MigrationCheckExec into it. Started from there, the tool lists what its folders hold.')}>
      <KeyValue item={[
        [t('Folder'), made.dir],
        ['config.yaml', made.file],
        ...made.folderList.map((one) => [t(FOLDER_LIST.find((folder) => folder.key === one.key)?.label ?? one.key), one.path]),
      ]} />
      <Box sx={{ display: 'flex', alignItems: 'center', gap: 1 }}>
        {isWindow && <ActionButton onClick={() => pathReveal(made.file)}>Show the folder</ActionButton>}
        <Typography color="text.secondary" sx={{ fontSize: 12.5 }}>{t('Work in it now: this window follows its config.yaml from here on, as if the tool had been started there.')}</Typography>
      </Box>
    </FormDialog>
  );
});
