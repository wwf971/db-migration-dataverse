// What the pages of the tool SQL to FetchXML share (view/Sql2FetchXml.jsx, Sql2FetchXmlTsql.jsx): the
// page a text is written on, and the words each target is said in.
import { observer } from 'mobx-react-lite';
import Box from '@mui/material/Box';
import Stack from '@mui/material/Stack';
import Typography from '@mui/material/Typography';
import LockOutlined from '@mui/icons-material/LockOutlined';
import { HeadLine, RenameButton, ResourceIcon, StickyHead, TitleLine } from '@wwf971/react-comp-misc/mui';
import { t } from '../i18n.js';

// what each target is called where it is said
export const WRITTEN_AS = { fetchxml: 'FetchXML', csharp: 'C# program', javascript: 'JavaScript program' };
export const NEW_WORD = { fetchxml: 'New FetchXML query', csharp: 'New C# program', javascript: 'New JavaScript program' };

// where the text of a query is: its own, or a version of a T-SQL text
export const QUERY_TEXT_COLUMN = {
  key: 'source', title: 'Text', isNoWrap: true,
  render: (row) => (row.source ? <Stack direction="row" sx={{ alignItems: 'center', gap: 0.5 }}><LockOutlined sx={{ fontSize: 13, color: 'text.secondary' }} /><span>{t('v{number} of {name}', { number: row.source.number, name: row.source.name })}</span></Stack> : t('written here')),
};

// a page as high as its place, so the two texts fill what the title and the controls leave
export const WorkPage = observer(function WorkPage({ kind, title, path, badge, lead, action, children }) {
  return (
    // the texts take the width: the page keeps a narrow edge at each side of them
    <Box sx={{ height: '100%', minHeight: 600, boxSizing: 'border-box', display: 'flex', flexDirection: 'column', px: 2, pt: 2.5, pb: 2 }}>
      {/* its head stays while a short window scrolls the page (StickyHead: doc/dmt_core_principle.md#the-app) */}
      <StickyHead gutter={2} sx={{ pb: 0.75 }}>
        <HeadLine action={action}>
          <TitleLine variant="h5" icon={<ResourceIcon kind={kind} size={30} />}>
            <Typography variant="h5" component="h1">{title}</Typography>
            {path && <RenameButton path={path} name={title} />}
            {badge}
          </TitleLine>
        </HeadLine>
      </StickyHead>
      {lead && <Typography color="text.secondary" sx={{ maxWidth: 860, fontSize: 14, flex: 'none' }}>{lead}</Typography>}
      {children}
    </Box>
  );
});
