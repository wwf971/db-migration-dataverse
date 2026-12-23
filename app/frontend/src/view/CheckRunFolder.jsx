// A folder for the Migration check execution tool, prepared step by step (doc/chk_impl_run_folder.md#in-the-app): which
// plan, which of its actions, what each side is reached through (a connection, or a pool: each of its accounts) and
// whether the passwords go with them, where the files go (a folder of the tool of its own, one there is, or a zip)
// and under which names, then what will be written. Plain YAML files, each under a name a person reads: the tool put
// into the folder lists them, and whoever runs the check chooses the plan and ticks the connections.
//
//   check-run-folder  { plan? | exec?, name? }   the questionnaire: of a check plan as it is now, or of the plan an execution
//                                                froze; neither: the first step asks which plan
//   CheckHandOnMenu   Export, on a page that hands its thing on in more than one way: each way said in its entry
import { useEffect, useState } from 'react';
import { observer } from 'mobx-react-lite';
import Alert from '@mui/material/Alert';
import Box from '@mui/material/Box';
import Checkbox from '@mui/material/Checkbox';
import FormControlLabel from '@mui/material/FormControlLabel';
import Stack from '@mui/material/Stack';
import TextField from '@mui/material/TextField';
import Typography from '@mui/material/Typography';
import CreateNewFolderOutlined from '@mui/icons-material/CreateNewFolderOutlined';
import FolderOpenOutlined from '@mui/icons-material/FolderOpenOutlined';
import FolderOutlined from '@mui/icons-material/FolderOutlined';
import DriveFolderUploadOutlined from '@mui/icons-material/DriveFolderUploadOutlined';
import FolderZipOutlined from '@mui/icons-material/FolderZipOutlined';
import Inventory2Outlined from '@mui/icons-material/Inventory2Outlined';
import KeyOutlined from '@mui/icons-material/KeyOutlined';
import KeyOffOutlined from '@mui/icons-material/KeyOffOutlined';
import ArticleOutlined from '@mui/icons-material/ArticleOutlined';
import { ActionButton, ActionMenu, DataTable, DetailDialog, ExportIcon, FormDialog, SelectField, StatusChip } from '@wwf971/react-comp-misc/mui';
import { NameTickList } from '@wwf971/react-comp-misc/mui/NameTickList.jsx';
import { ChoiceCards, StepDialog } from '@wwf971/react-comp-misc/mui/StepDialog.jsx';
import { isApp } from '../api.js';
import { exportFileDownload, fileNameOf } from '../plugins/export-file.jsx';
import { store } from '../store.js';
import { t } from '../i18n.js';
import { CheckPlanDocument } from './CheckPlanDocument.jsx';
import { ACTION_KIND_LABEL, isThroughUsable, runFolderFileListOf, runFolderFileNameWhy, runFolderSecretOf, runFolderThroughOptionList, throughKeyOf, throughNameText, throughWhyText, versionText } from './check-data.js';

// why a name typed for a file or a folder cannot be one, in words
const nameWhyText = (why) => (why === 'empty' ? t('Give it a name.') : why ? t('A name cannot contain < > : " / \\ | ? *, nor end with a dot or a space.') : '');

// Export of a page whose thing leaves it in more than one way: the ways as parallel entries, each with what it makes
// (the first opens the export panel, where a pack or a YAML file each is chosen: file/PackDialog.jsx)
export function CheckHandOnMenu({ packLabel = 'As a pack or YAML files…', packDetail = 'One zip, or a YAML file each: to keep, to send, or to import in another workspace', packWhy = '', onPack, folderWhy = '', onFolder }) {
  return (
    <ActionMenu isLabelShown label="Export" icon={<ExportIcon />} itemList={[
      { id: 'pack', label: packLabel, detail: t(packDetail), icon: <Inventory2Outlined fontSize="small" />, disabled: Boolean(packWhy), disabledWhy: packWhy },
      { id: 'folder', label: 'For the execution tool…', detail: t('Plain YAML files in a folder of the execution tool: the plan, its database connections, its config file'), icon: <CreateNewFolderOutlined fontSize="small" />,
        disabled: Boolean(folderWhy), disabledWhy: folderWhy },
    ]} onChoose={(item) => (item.id === 'pack' ? onPack() : onFolder())} />
  );
}

// what a side is reached through: chosen, then each of its accounts with what the tool will still ask
function SideThrough({ side, value, onChange, isSecretTaken }) {
  const found = side.throughList.find((one) => throughKeyOf(one) === value);
  const name = side.isMissing ? t('a database that is gone') : side.name;
  // nothing of its own database the tool can use: why, so it is known what to choose instead
  const ownWhy = side.name ? throughWhyText(side.throughList.find((one) => !one.isOther && one.why), t) : '';
  return (
    <Box>
      <SelectField label={t(side.side === 'source' ? 'Source: {name}' : 'Target: {name}', { name: name || t('bound to nothing') })} value={value} onChange={onChange} emptyLabel={t('choose a connection or a pool')}
        slotProps={found ? { select: { renderValue: () => throughNameText(found, t) } } : undefined} optionList={runFolderThroughOptionList(side.throughList, t)} />
      <Box sx={{ mt: 0.75, pl: 1.75, minHeight: 24 }}>
        {side.isMissing && !found?.why && <Typography variant="body2" color="warning.main">{t(found ? 'The database the plan had for this side is gone; its connection is still here: make sure it reaches the one to check.' : 'The database the plan had for this side is gone: choose what reaches the one to check.')}</Typography>}
        {found?.why && <Typography variant="body2" color="warning.main">{t('The plan uses this one, but the execution tool cannot: {why}. Choose another.', { why: throughWhyText(found, t) })}</Typography>}
        {!found && !side.isMissing && ownWhy && <Typography variant="body2" color="warning.main">{t('What reaches {name} here cannot be used: {why}', { name: side.name, why: ownWhy })}</Typography>}
        {found?.isOther && !found.why && side.name && !side.isMissing && <Typography variant="body2" color="warning.main" sx={{ mb: 0.5 }}>{t('It is not a connection of {name}: the check will read the database it reaches.', { name: side.name })}</Typography>}
        {(found && !found.why ? found.connectionList : []).map((one) => (
          <Stack key={one.id} direction="row" spacing={1} sx={{ alignItems: 'center', minWidth: 0, py: 0.25 }}>
            <Typography variant="body2" noWrap sx={{ flex: '0 1 auto', minWidth: 0 }}>{one.name}</Typography>
            <Typography variant="body2" color="text.secondary" noWrap sx={{ flex: '1 1 0', minWidth: 0 }}>{[one.url, one.user].filter(Boolean).join(' · ')}</Typography>
            {one.secret !== 'none' && <StatusChip status={one.secret === 'kept' && isSecretTaken ? 'done' : 'pending'} label={one.secret === 'kept' && isSecretTaken ? 'goes with it' : 'typed in the tool'} />}
          </Stack>
        ))}
      </Box>
    </Box>
  );
}

// the plan that goes into the folder, read whole over the questionnaire: as it is now, or as the execution froze it
function PlanLook({ plan, exec, onClose }) {
  const [data, setData] = useState(null);
  useEffect(() => {
    let isLive = true;
    const load = exec ? store.call('check/exec/frozen', { id: exec }).then((frozen) => ({ plan: frozen.view, frozen })) : store.call('check/plan/get', { id: plan }).then((one) => ({ plan: one }));
    load.then((out) => isLive && setData(out)).catch((error) => isLive && setData({ error: error.message }));
    return () => { isLive = false; };
  }, [plan, exec]);
  return (
    <DetailDialog title={data?.plan?.name ?? t('Reading…')} onClose={onClose} isLarge>
      {data?.error && <Alert severity="error">{data.error}</Alert>}
      {data?.plan && <Box sx={{ flex: 1, minHeight: 0, overflowY: 'auto', overscrollBehaviorY: 'contain', bgcolor: 'action.hover', borderRadius: 1, py: 2 }}><CheckPlanDocument plan={data.plan} frozen={data.frozen} /></Box>}
    </DetailDialog>
  );
}

const CheckRunFolder = observer(function CheckRunFolder({ plan: planGiven = '', exec = '', name: nameGiven = '', onClose }) {
  const isPlanAsked = !planGiven && !exec;
  const planList = store.listShown(store.checkPlanList).filter((one) => !one.problem);
  const [plan, setPlan] = useState(planGiven);
  const [pair, setPair] = useState('');
  const [seen, setSeen] = useState(null);
  const [actionIdList, setActionIdList] = useState([]);
  const [throughBy, setThroughBy] = useState({});
  const [isSecretTaken, setIsSecretTaken] = useState(true);
  const [container, setContainer] = useState(isApp() ? 'folder' : 'zip');
  // the names of the folder and of the plan file: those of the plan until a person types others
  const [folderName, setFolderName] = useState('');
  const [planFileName, setPlanFileName] = useState('');
  const [nameStart, setNameStart] = useState({ folderName: '', planFileName: '' });
  // the name typed for the file of a connection, by its id (none: the name of the connection)
  const [fileNameBy, setFileNameBy] = useState({});
  const [outputFolder, setOutputFolder] = useState('');
  // the folder the workbook of a check item is written into as the item ends, by the id of its action (none: export/ of the run)
  const [actionFolderBy, setActionFolderBy] = useState({});
  // that folder for every check item naming none of its own: with placeholders, a folder each
  const [actionFolderDefault, setActionFolderDefault] = useState('');
  const [isAutoExcel, setIsAutoExcel] = useState(true);
  const [isConnectionTaken, setIsConnectionTaken] = useState(true);
  const [description, setDescription] = useState('');
  const [isPlanLooked, setIsPlanLooked] = useState(false);
  // written: where, and what is still typed in the tool
  const [done, setDone] = useState(null);
  const of = exec ? { exec } : { plan };
  useEffect(() => {
    setSeen(null);
    if (!plan && !exec) return undefined;
    let isLive = true;
    store.call('check/run-folder/preview', { ...of, pair }).then((out) => {
      if (!isLive) return;
      setSeen(out);
      setActionIdList(out.actionList.filter((one) => !one.why).map((one) => one.id));
      setActionFolderBy({});
      setThroughBy(Object.fromEntries(out.sideList.map((one) => [one.side, one.chosen ? throughKeyOf(one.chosen) : ''])));
      // a name not typed over follows the plan read
      setFolderName((before) => (!before || before === nameStart.folderName ? out.folderName : before));
      setPlanFileName((before) => (!before || before === nameStart.planFileName ? out.planFileName : before));
      setNameStart({ folderName: out.folderName, planFileName: out.planFileName });
    }).catch((error) => isLive && setSeen({ error: error.message }));
    return () => { isLive = false; };
  }, [plan, exec, pair]); // eslint-disable-line react-hooks/exhaustive-deps
  const isRead = Boolean(seen && !seen.error);
  const sideList = seen?.sideList ?? [];
  const secret = runFolderSecretOf(sideList, throughBy);
  const isThroughReady = isRead && sideList.every((one) => isThroughUsable(one, throughBy[one.side]));
  // the side still without one the tool can use, named where the next step is greyed
  const throughLack = sideList.find((one) => !isThroughUsable(one, throughBy[one.side]));
  const throughWhy = throughLack ? t(throughLack.side === 'source' ? 'Choose a connection or a pool the tool can use for the source.' : 'Choose a connection or a pool the tool can use for the target.') : '';
  const isSecretNone = isThroughReady && !secret.keptCount;
  const isSecretIn = isSecretTaken && secret.keptCount > 0;
  // the connections whose password whoever runs the tool types there
  const typedList = isSecretIn ? secret.lackList : secret.askedList;
  const readWhy = seen?.error || t('Reading…');
  const taken = (seen?.actionList ?? []).filter((one) => actionIdList.includes(one.id));
  // what reaches each side: chosen in its step, and changed again where everything is confirmed
  const throughFields = sideList.map((side) => <SideThrough key={side.side} side={side} value={throughBy[side.side] ?? ''} onChange={(value) => setThroughBy((before) => ({ ...before, [side.side]: value }))} isSecretTaken={isSecretTaken} />);
  const planText = isRead ? [seen.origin.versionNumber ? t('version {number}', { number: seen.origin.versionNumber }) : '', seen.origin.isUnsaved ? t('with changes not saved') : '', exec ? t('as the execution froze it') : '',
    t('{count} of {total} actions', { count: taken.length, total: seen.actionList.length })].filter(Boolean).join(' · ') : '';
  const isInto = container === 'into';
  const fileList = isRead ? runFolderFileListOf(sideList, throughBy, { folder: isInto ? null : seen.folder, planFileName, fileNameBy, isConfig: !isInto, isConnectionTaken: !isInto || isConnectionTaken }) : [];
  // a name that cannot be one, and two files of one name: said where they are typed, and where the last step is greyed
  const planNameWhy = nameWhyText(runFolderFileNameWhy(planFileName));
  const folderNameWhy = isInto ? '' : nameWhyText(runFolderFileNameWhy(folderName));
  const connectionRowList = fileList.filter((one) => one.kind === 'connection');
  const connectionNameWhy = (row) => nameWhyText(runFolderFileNameWhy(row.fileName))
    || (connectionRowList.some((other) => other.id !== row.id && other.fileName.toLowerCase() === row.fileName.toLowerCase()) ? t('Two connection files have this name: give one another.') : '');
  const nameWhy = planNameWhy || folderNameWhy || connectionRowList.map(connectionNameWhy).find(Boolean) || '';
  // a folder of results is a path: what no path holds is said where it is typed, and where the next step is greyed
  const folderWhyOf = (said) => (/[<>"|?*]/.test(said ?? '') ? t('A folder cannot contain < > " | ? *.') : /\$\{[^}]*$/.test(said ?? '') ? t('A placeholder is closed by }: ${index:02}') : '');
  const folderWhy = folderWhyOf(outputFolder) || folderWhyOf(actionFolderDefault) || taken.map((one) => folderWhyOf(actionFolderBy[one.id])).find(Boolean) || '';
  const ownFolderCount = actionFolderDefault.trim() ? taken.length : taken.filter((one) => (actionFolderBy[one.id] ?? '').trim()).length;
  const fileText = (row) => (row.kind === 'config' ? t('Which folders the tool works in: connections, plans, results') : row.kind === 'plan' ? t('The plan {name}, {what}', { name: seen.name, what: planText })
    : [t(row.sideList.length > 1 ? 'Source and target: {name}' : row.sideList[0] === 'source' ? 'Source: {name}' : 'Target: {name}', { name: row.name }), row.url, row.user].filter(Boolean).join(' · '));
  const write = () => store.run('check-run-folder', async () => {
    const param = { ...of, pair, actionList: actionIdList, description: description.trim(), isSecretTaken, container, planFileName: planFileName.trim(), outputFolder: outputFolder.trim(),
      autoExcel: isAutoExcel, actionOutputFolderDefault: actionFolderDefault.trim(), actionOutputFolder: Object.fromEntries(actionIdList.map((id) => [id, (actionFolderBy[id] ?? '').trim()]).filter(([, folder]) => folder)),
      connectionFileName: Object.fromEntries(Object.entries(fileNameBy).filter(([, name]) => name.trim()).map(([id, name]) => [id, name.trim()])),
      through: Object.fromEntries(sideList.map((one) => { const [kind, ...rest] = throughBy[one.side].split(':'); return [one.side, { kind, id: rest.join(':') }]; })) };
    let out;
    if (container === 'folder') {
      const parent = (await window.dmtApp.folderPick({ title: t('Where should the folder be made?') })).data?.path;
      if (!parent) return null;
      out = await store.call('check/run-folder/write', { ...param, path: parent, folderName: folderName.trim() });
    } else if (isInto) {
      const folder = (await window.dmtApp.folderPick({ title: t('The folder of the execution tool (the one holding its config.yaml)') })).data?.path;
      if (!folder) return null;
      out = await store.call('check/run-folder/write', { ...param, path: folder, isConnectionTaken });
    } else if (isApp()) {
      const path = (await window.dmtApp.fileSavePick({ title: t('Save the zip'), defaultPath: `${fileNameOf(folderName.trim() || seen.name, 'check')}.zip`, filterList: [{ name: t('A zip'), extensions: ['zip'] }] })).data?.path;
      if (!path) return null;
      out = await store.call('check/run-folder/write', { ...param, path, folderName: folderName.trim() });
    } else {
      out = await store.call('check/run-folder/write', { ...param, folderName: folderName.trim() });
      await exportFileDownload('check/run-folder/download', out.exportId);
    }
    setDone(out);
    return out;
  }, (out) => (out ? t('Written: {file}', { file: out.path ?? out.fileName }) : t('Nothing was written')));
  if (done) return <RunFolderDone done={done} onClose={onClose} />;
  const connectionNameField = (row) => (
    <TextField variant="standard" size="small" fullWidth value={fileNameBy[row.id] ?? row.fileName} error={Boolean(connectionNameWhy(row))} helperText={connectionNameWhy(row) || undefined}
      onChange={(event) => setFileNameBy((before) => ({ ...before, [row.id]: event.target.value }))} slotProps={{ htmlInput: { 'aria-label': t('Name of the file of the connection {name}', { name: row.name }), style: { fontSize: 13 } } }} />
  );
  const stepList = [
    ...(isPlanAsked ? [{ id: 'plan', label: t('Plan'), title: t('Which migration check plan should be run?'), isReady: Boolean(plan), why: t('Choose a migration check plan first.'),
      lead: t('As it is now, its changes not saved included.'),
      body: <SelectField label={t('Migration check plan')} value={plan} onChange={(next) => { setPair(''); setPlan(next); }} emptyLabel={t('choose one')}
        optionList={planList.map((one) => ({ value: one.id, label: `${one.isExample ? `${one.name} (${t('example')})` : one.name} · ${versionText(one.version, t)}` }))} /> }] : []),
    { id: 'actions', label: t('Check actions'), title: t('Which actions should the tool run?'), isReady: isRead && actionIdList.length > 0, why: isRead ? t('Tick one action at least.') : readWhy,
      lead: t('They run in the order of the plan, each as the plan says it. One the tool cannot run says why.'),
      body: !isRead ? (seen?.error ? <Alert severity="error">{seen.error}</Alert> : <Typography variant="body2" color="text.secondary">{t('Reading…')}</Typography>) : (
        <Stack spacing={1.25}>
          {seen.pairList.length > 1 && (
            <SelectField label={t('The two databases: the tool checks one pair at a time')} value={seen.pair} onChange={setPair}
              optionList={seen.pairList.map((one) => ({ value: one.id, label: t('{source} → {target}: {count} actions', { source: one.source.name || one.source.param, target: one.target.name || one.target.param, count: one.actionCount }) }))} />
          )}
          <NameTickList height={seen.pairList.length > 1 ? 290 : 350} valueList={actionIdList} onChange={setActionIdList} placeholder="Find an action" empty="The plan has no action that runs."
            countText={(ticked, total) => t('{ticked} of {total} actions ticked', { ticked, total })}
            itemList={seen.actionList.map((one) => ({ id: one.id, name: one.name, sub: `${one.source} → ${one.target}`, isDisabled: Boolean(one.why), note: one.why || t(ACTION_KIND_LABEL[one.kind] ?? one.kind) }))} />
          {seen.leftOutList.length > 0 && <Typography variant="body2" color="text.secondary">{t('{count} more do not run in the plan either (switched off, or what they need is not there).', { count: seen.leftOutList.length })}</Typography>}
        </Stack>
      ) },
    { id: 'connections', label: t('Connections'), title: t('How does the tool reach the two databases?'), isReady: isThroughReady, why: isRead ? throughWhy : readWhy,
      lead: t('These go into the folder, so nobody has to make them there. A pool goes as all of its accounts, sharing the work.'),
      body: (
        <Stack spacing={2}>
          {throughFields}
          <Typography variant="subtitle2">{t('The passwords and keys of these connections')}</Typography>
          <ChoiceCards label={t('The passwords and keys of these connections')} value={isSecretTaken && !isSecretNone ? 'with' : 'without'} onChange={(value) => setIsSecretTaken(value === 'with')} optionList={[
            { value: 'with', label: t('Put them in'), icon: <KeyOutlined />, description: t('The tool starts ready to run. They lie in the folder in clear: whoever has it can use them.'), isDisabled: isSecretNone, why: t('None of these connections has one kept here.') },
            { value: 'without', label: t('Leave them out'), icon: <KeyOffOutlined />, description: t('Whoever runs the check types them in the tool, each time it is started.') },
          ]} />
        </Stack>
      ) },
    { id: 'where', label: t('Folder'), title: t('Where do the files go?'), isReady: !planNameWhy && !folderNameWhy, why: planNameWhy || folderNameWhy,
      lead: t('Where it is saved is asked at the end. The files are plain YAML: each may be renamed and changed by hand, and the tool tells what a file is by what it holds.'),
      body: (
        <Stack spacing={2}>
          <ChoiceCards label={t('Where do the files go?')} value={container} onChange={setContainer} optionList={[
            { value: 'folder', label: t('A new folder'), icon: <FolderOutlined />, description: t('A folder of the tool of its own: its config file, its folders of connections, of plans and of results. Only the tool itself is missing from it.'), isDisabled: !isApp(), why: t('A browser cannot write a folder: choose the zip.') },
            { value: 'into', label: t('A folder of the tool there is'), icon: <DriveFolderUploadOutlined />, description: t('The plan and its connections are added to the folders its config file names. No file there is replaced.'), isDisabled: !isApp(), why: t('A browser cannot write into a folder: choose the zip.') },
            { value: 'zip', label: t('A zip'), icon: <FolderZipOutlined />, description: t('The new folder as one file to send; extracted, it is the folder.') },
          ]} />
          {!isInto && <TextField label={t('Name of the folder')} value={folderName} onChange={(event) => setFolderName(event.target.value)} error={Boolean(folderNameWhy)}
            helperText={folderNameWhy || t('The tool is put into this folder: MigrationCheckExec.exe beside its config.yaml.')} />}
          <TextField label={t('Name of the plan file')} value={planFileName} onChange={(event) => setPlanFileName(event.target.value)} error={Boolean(planNameWhy)}
            helperText={planNameWhy || t('A name of your own: the tool tells a plan file by what it holds, not by its name. It ends with .yaml.')} />
          {!isInto && <TextField label={t('What it is for (optional)')} value={description} onChange={(event) => setDescription(event.target.value)} helperText={t('Shown at the top of the tool, to whoever runs it.')} />}
          {isInto && <FormControlLabel control={<Checkbox checked={isConnectionTaken} onChange={(event) => setIsConnectionTaken(event.target.checked)} />}
            label={<Box><Typography variant="body2">{t('Write the connection files too')}</Typography><Typography variant="body2" color="text.secondary">{t(isConnectionTaken ? 'One there already that holds the same connection is kept as it is.' : 'The plan alone: its connections are in that folder already, or are made in the tool.')}</Typography></Box>} />}
        </Stack>
      ) },
    { id: 'results', label: t('Results'), title: t('Where do the results go?'), isReady: !folderWhy, why: folderWhy,
      lead: t('The tool writes each run into a new folder. As each check item ends it also writes an Excel workbook of its rows with problems. Where they go is said here, and may be changed in the plan file by hand.'),
      body: (
        <Stack spacing={1.5}>
          <TextField label={t('Folder of the results of this plan (optional)')} value={outputFolder} onChange={(event) => setOutputFolder(event.target.value)} placeholder={t('e.g. {example}', { example: '${index:02}.${name}' })}
            error={Boolean(folderWhyOf(outputFolder))}
            helperText={folderWhyOf(outputFolder) || t('Under the output folder of the tool. Empty: a folder named as the plan. Each run is a new folder in it, named by its time. Placeholders: {list}', { list: '${index:02} ${name} ${version}' })} />
          <FormControlLabel control={<Checkbox checked={isAutoExcel} onChange={(event) => setIsAutoExcel(event.target.checked)} />}
            label={<Box><Typography variant="body2">{t('The tool writes an Excel workbook of the rows with problems as each check item ends')}</Typography><Typography variant="body2" color="text.secondary">{t('Said in config.yaml (autoExcel): whoever runs the tool may still switch it off on its first page.')}</Typography></Box>} />
          <Stack direction="row" spacing={1} sx={{ alignItems: 'flex-start' }}>
            <TextField sx={{ flex: 1, minWidth: 0 }} label={t('Folder of the Excel workbook of every check item (optional)')} value={actionFolderDefault} onChange={(event) => setActionFolderDefault(event.target.value)}
              placeholder={t('export/ of the run')} error={Boolean(folderWhyOf(actionFolderDefault))}
              helperText={folderWhyOf(actionFolderDefault) || t('Under the output folder of the tool. Empty: export/ of the run. With placeholders it is a folder each: {list}', { list: '${index:02} ${name} ${sourceTable} ${targetTable} ${kind} ${plan} ${run}' })} />
            <ActionButton icon={<FolderOutlined />} sx={{ mt: 1, flex: 'none' }}
              onClick={() => setActionFolderDefault(`${outputFolder.trim().replace(/[\\/]+$/, '') || '\${plan}'}/\${index:02}.\${name}`)}>
              A folder each, by its number and name
            </ActionButton>
          </Stack>
          <Box>
            <Typography variant="subtitle2">{t('A folder of its own for one check item (optional)')}</Typography>
            <Typography variant="body2" color="text.secondary">{t('Typed here, it takes the place of the folder above for that check item. The file is named by the time, the place and the name of its check item.')}</Typography>
          </Box>
          <DataTable rowList={taken} rowKey={(row) => row.id}
            columnList={[
              { key: 'number', title: 'No.', isNum: true, isTight: true, render: (row) => taken.indexOf(row) + 1 },
              { key: 'name', title: 'Check action', render: (row) => row.name },
              { key: 'folder', title: 'Folder of its workbook', render: (row) => (
                <TextField variant="standard" size="small" fullWidth value={actionFolderBy[row.id] ?? ''} placeholder={actionFolderDefault.trim() || t('export/ of the run')} error={Boolean(folderWhyOf(actionFolderBy[row.id]))}
                  onChange={(event) => setActionFolderBy((before) => ({ ...before, [row.id]: event.target.value }))}
                  slotProps={{ htmlInput: { 'aria-label': t('Folder of the workbook of {name}', { name: row.name }), style: { fontSize: 13 } } }} />
              ) },
            ]} />
        </Stack>
      ) },
    { id: 'review', label: t('Confirm'), title: t('Is this what should be written?'), isReady: isThroughReady && taken.length > 0 && !nameWhy, why: isRead ? throughWhy || nameWhy : readWhy,
      lead: t('The tool put into the folder lists the plan and the connections: whoever runs it chooses the plan, ticks the connections of each side and presses Start. Each run writes its results into a new folder.'),
      body: isRead && (
        <Stack spacing={2}>
          <Stack direction="row" spacing={1.5} sx={{ alignItems: 'center' }}>
            <Box sx={{ flex: 1, minWidth: 0 }}>
              <Typography variant="subtitle2" noWrap>{t('The plan: {name}', { name: seen.name })}</Typography>
              <Typography variant="body2" color="text.secondary">{planText}</Typography>
              <Typography variant="body2" color="text.secondary">
                {[t(isAutoExcel ? 'An Excel workbook of the rows with problems is written as each check item ends' : 'No Excel workbook is written as a check item ends'),
                  isAutoExcel && ownFolderCount ? t('{count} check items name a folder of their own for it', { count: ownFolderCount }) : ''].filter(Boolean).join(' · ')}
              </Typography>
            </Box>
            <ActionButton icon={<ArticleOutlined />} onClick={() => setIsPlanLooked(true)}>Read the plan…</ActionButton>
          </Stack>
          <Typography variant="subtitle2">{t('The connections: chosen otherwise here, if these are not the ones')}</Typography>
          {throughFields}
          <Typography variant="subtitle2">{container === 'zip' ? t('The files of the zip') : isInto ? t('The files added to the folder of the tool') : t('The files of the folder {name}', { name: folderName.trim() })}</Typography>
          <DataTable rowList={fileList} rowKey={(row) => `${row.kind}:${row.id ?? ''}`}
            columnList={[
              { key: 'file', title: 'File', isNoWrap: true, render: (row) => (row.kind === 'connection' ? (
                <Stack direction="row" spacing={0.5} sx={{ alignItems: 'baseline', minWidth: 220 }}>
                  {!isInto && <Typography variant="body2" color="text.secondary" noWrap sx={{ fontSize: 13, flex: 'none' }}>{seen.folder.connection}/</Typography>}
                  {connectionNameField(row)}
                </Stack>
              ) : row.file) },
              { key: 'what', title: 'What it holds', render: (row) => <Typography variant="body2" sx={{ fontSize: 12.5, overflowWrap: 'anywhere' }}>{fileText(row)}</Typography> },
              { key: 'secret', title: 'Password', isNoWrap: true, render: (row) => (row.kind !== 'connection' || row.secret === 'none' ? '–' : row.secret === 'kept' && isSecretTaken ? t('in the file') : t('typed in the tool')) },
            ]} />
          {isSecretIn && <Alert severity="warning">{t('It holds passwords or keys in clear. Hand it only to who may use them, and delete it when the check is done.')}</Alert>}
          {typedList.length > 0 && (
            <Alert severity="info">{t('Typed in the tool when it is started: {names}', { names: typedList.map((one) => one.name).join(', ') })}</Alert>
          )}
        </Stack>
      ) },
  ];
  return (
    <>
      <StepDialog title={nameGiven ? t('Prepare {name} for the execution tool', { name: nameGiven }) : t('Prepare a folder for the execution tool')} stepList={stepList}
        finishLabel={t(container === 'zip' ? 'Save the zip…' : isInto ? 'Choose the folder and write…' : 'Choose where and write…')}
        finishIcon={<CreateNewFolderOutlined />} busyKey="check-run-folder" onFinish={write} onClose={onClose} />
      {isPlanLooked && <PlanLook plan={plan} exec={exec} onClose={() => setIsPlanLooked(false)} />}
    </>
  );
});

// written: what to do with it, in the order it is done
function RunFolderDone({ done, onClose }) {
  const isZip = done.container === 'zip';
  const isInto = done.container === 'into';
  const folder = done.path ? (isZip ? done.path.replace(/[\\/][^\\/]*$/, '') : done.path) : '';
  const first = isInto ? t('1. Start the tool of that folder, or press Refresh on its first page: the plan {file} is listed.', { file: done.planFile })
    : isZip ? t('1. Extract it, and put MigrationCheckExec.exe into the folder, beside its config.yaml.') : t('1. Put MigrationCheckExec.exe into the folder, beside its config.yaml.');
  return (
    <FormDialog title={t(isZip ? 'The zip is ready' : isInto ? 'The files are added' : 'The folder is ready')} onClose={onClose} actionLabel={t('Show the folder')} actionIcon={<FolderOpenOutlined />} onAction={folder && isApp() ? () => window.dmtApp.pathOpen(folder) : undefined}
      lead={done.path ?? done.fileName}>
      {[first, t('2. In the tool, choose the plan and tick the connections of each side.'),
        done.secretLackList.length ? t('3. Type the passwords it asks for, then press Start.') : t('3. Press Start.')].map((one) => <Typography key={one} variant="body2">{one}</Typography>)}
      {isInto && <Typography variant="body2" color="text.secondary">{[t('Written: {file}', { file: done.fileList.join(', ') || '–' }), done.keptList.length ? t('{count} connection files were there already, the same: kept as they are.', { count: done.keptList.length }) : ''].filter(Boolean).join(' ')}</Typography>}
      {done.isSecretIn && <Alert severity="warning">{t('It holds passwords or keys in clear. Hand it only to who may use them, and delete it when the check is done.')}</Alert>}
    </FormDialog>
  );
}

export const checkRunFolderDialogs = { 'check-run-folder': CheckRunFolder };
