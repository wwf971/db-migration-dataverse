// The tutorial (doc/dmt_impl_tutorial.md): a doc page outside the tool (db-migration-doc, its portal
// Tutorial), shown in a frame of a large dialog. The backend says where it is (tutorial/find: the first
// place of tutorial.sourceList that answers) and which portal to show; the frame opens that portal by its
// name, in the language of the app. When no place answers, the dialog says so and what was tried: the
// tool goes on without it.
import { useEffect, useState } from 'react';
import { observer } from 'mobx-react-lite';
import Alert from '@mui/material/Alert';
import Box from '@mui/material/Box';
import Typography from '@mui/material/Typography';
import OpenInNewOutlined from '@mui/icons-material/OpenInNewOutlined';
import RefreshOutlined from '@mui/icons-material/RefreshOutlined';
import { ActionButton, DataTable, DetailDialog, StatusChip } from '@wwf971/react-comp-misc/mui';
import { apiCall, backendGet } from '../api.js';
import { language, t } from '../i18n.js';

const KIND_WORD = { url: 'a page served', build: 'a static build', file: 'an html file' };

// the address the frame opens: the place found (a url, or the backend's route of a static build) with
// the portal named and the language of the app as the place inside it
function tutorialAddressGet(found, portal, backendUrl, languageCode) {
	const base = found.kind === 'url' ? found.path : `${backendUrl}${found.path}`;
	const url = new URL(base);
	if (portal) url.searchParams.set('portal', portal);
	url.searchParams.set('at', `?lang=${languageCode}`);
	return url.href;
}

export const TutorialDialog = observer(function TutorialDialog({ onClose }) {
	const [answer, answerSet] = useState(null);
	const [backendUrl, backendUrlSet] = useState('');
	const [round, roundSet] = useState(0);
	useEffect(() => {
		let isLive = true;
		answerSet(null);
		Promise.all([apiCall('tutorial/find'), backendGet()])
			.then(([data, backend]) => { if (isLive) { answerSet({ data }); backendUrlSet(backend.url ?? ''); } })
			.catch((error) => { if (isLive) answerSet({ error: error.message }); });
		return () => { isLive = false; };
	}, [round]);
	const found = answer?.data?.found;
	const address = found ? tutorialAddressGet(found, answer.data.portal, backendUrl, language.code) : '';
	const headerActions = (
		<>
			<ActionButton size="small" variant="text" icon={<RefreshOutlined />} onClick={() => roundSet((one) => one + 1)}>{t('Look again')}</ActionButton>
			{/* in the app, a window of its own (electron/main.js: a page of localhost), else the browser */}
			<ActionButton size="small" variant="text" icon={<OpenInNewOutlined />} disabled={!address} disabledWhy={t('Nothing is found to open.')}
				onClick={() => window.open(address, '_blank', 'noopener')}>{t('Open on its own')}</ActionButton>
		</>
	);
	return (
		<DetailDialog title={t('Tutorial')} isLarge onClose={onClose} headerActions={headerActions}>
			{!answer ? <Typography variant="body2" color="text.secondary">{t('Looking for the tutorial…')}</Typography>
				: answer.error ? <Alert severity="error">{answer.error}</Alert>
					: found ? (
						<Box sx={{ flex: 1, minHeight: 0, display: 'flex', flexDirection: 'column', gap: 1 }}>
							<Typography variant="caption" color="text.secondary">{t('Shown from {place} ({kind})', { place: found.source, kind: t(KIND_WORD[found.kind] ?? found.kind) })}</Typography>
							<Box component="iframe" title={t('Tutorial')} src={address}
								sx={{ flex: 1, minHeight: 0, width: '100%', border: 1, borderColor: 'divider', borderRadius: 1, bgcolor: 'background.paper' }} />
						</Box>
					) : <TutorialNotFound triedList={answer.data.triedList ?? []} />}
		</DetailDialog>
	);
});

// no place answered: what was tried, and how to give the tool one
function TutorialNotFound({ triedList }) {
	return (
		<Box sx={{ display: 'flex', flexDirection: 'column', gap: 2 }}>
			<Alert severity="error">{t('The tutorial is not found: none of the places the settings name answers.')}</Alert>
			<DataTable tableId="tutorial-tried" rowList={triedList} rowKey={(row) => row.source}
				columnList={[
					{ key: 'source', title: 'Place', render: (row) => row.source },
					{ key: 'kind', title: 'What it would be', isNoWrap: true, render: (row) => <StatusChip status="warning" label={t(KIND_WORD[row.kind] ?? row.kind)} /> },
					{ key: 'why', title: 'Why not', render: (row) => row.why },
				]} />
			<Typography variant="body2" color="text.secondary">
				{t('The tutorial is a doc page kept outside the tool (db-migration-doc). Serve it (launch-dev db-mig-doc), or build it where a place names (react-doc build db-migration-doc --out db-migration-doc-build), or name where it is in tutorial.sourceList of config.yaml in the data folder.')}
			</Typography>
		</Box>
	);
}
