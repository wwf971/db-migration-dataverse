// What a pack is to its lock (doc/dmt_impl_pack.md#a-locked-pack; the core checks it, rust-common/pack/src/lib.rs),
// said wherever the check plan file is shown (the setup, the head of a run or of a folder examined): the
// kit's, as every tool of db-migration-tool says it (PackLock.jsx of react-comp-misc's Material UI kit): a
// locked pack intact, one quiet line, its hash copied by a click; a locked pack changed since it was locked,
// a red warning above the rest. A warning, never a refusal: the plan is read and run all the same. What the
// core said changed is put in the page's words (said)
import { PackLockAlert as KitPackLockAlert, PackLockLine } from '@wwf971/react-comp-misc/mui/PackLock.jsx';
import { said } from '../i18n.js';

export { PackLockLine };
export const PackLockAlert = (props) => <KitPackLockAlert problemOf={said} {...props} />;
