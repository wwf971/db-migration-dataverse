// What the diagram modules of react-doc import as the page's common ui (main/frontend/UICommon.js),
// answered by the app (vite.config.mjs): the icons, which are all they take of it. The page's own
// module also carries the layout of a doc page, which the app does not have.
export * from 'lucide-react';
export { Boxes as ProjectIcon } from 'lucide-react';

export function Skeleton({ className = '', ...props }) {
  return <div data-slot="skeleton" className={className} {...props} />;
}
