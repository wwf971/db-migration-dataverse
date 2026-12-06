// The build target this page runs as (doc/dmt_impl_build.md#build-targets): its name, its icon, the
// tools it holds. One built renderer serves every target: the page is handed all of them and finds
// its own when it opens (vite.config.mjs: the app names it, a browser with ?target={id}, else the first).
const FALLBACK = { id: 'db-migration-tool', name: 'DB Migration Tool', toolList: ['migration', 'check', 'sql2fetchxml', 'check-input'], iconSvg: '' };

export const target = globalThis.window?.dmtTarget ?? FALLBACK;
// its icon as drawn, for an image of the page
export const targetIconUrl = `data:image/svg+xml;utf8,${encodeURIComponent(target.iconSvg)}`;
