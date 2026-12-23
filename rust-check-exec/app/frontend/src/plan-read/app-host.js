// What the views of the Migration check drawn here (the plan as a document, the scenes of a plan) take of
// the page beside what src/kit-host.js gives, given when they are loaded and before any of them is drawn:
// their words (the dictionaries of that tool, joined to the page's own: i18n.js dictionaryJoin; English
// says a check action as a check item), and the kinds of resources with their icons (the mark of a plan
// at the head of its document: ResourceIcon of the kit).
import { hostSet } from '@wwf971/react-comp-misc/mui/host.js';
import { CARD_ICON_BY_NAME } from '@react-doc/package/cloud-dev-vis/comp-mdx/card-diagram/CompactCard.jsx';
import { EN_CHECK } from '@dmt-app/i18n-en-check.js';
import { JA as JA_APP } from '@dmt-app/i18n-ja.js';
import { KIND } from '@dmt-app/resource.js';
import { dictionaryJoin } from '../i18n.js';

dictionaryJoin('ja', JA_APP);
dictionaryJoin('en', EN_CHECK);
hostSet({ resource: { KIND, statusToneOf: () => null, pathIsRenamable: () => false }, iconByName: CARD_ICON_BY_NAME });
