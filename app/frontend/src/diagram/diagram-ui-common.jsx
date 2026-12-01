// What the diagram modules of react-doc import as the page's common ui (main/frontend/UICommon.js),
// answered by the app (vite.config.mjs): the icons, which are most of what they take of it. The page's
// own module also carries the layout of a doc page, which the app does not have.
export * from 'lucide-react';
export { Boxes as ProjectIcon } from 'lucide-react';

export function Skeleton({ className = '', ...props }) {
  return <div data-slot="skeleton" className={className} {...props} />;
}

// The lines of a code block as the component Code of react-doc draws them (a card of a diagram holding
// code). A doc page draws them with the highlighter of its documents
// (fumadocs' DynamicCodeBlock); an app has none, so the lines are drawn as they are, in the frame and
// with the attributes a fence has (data-view, data-language: react-doc's code-fence.css), the title above
// them. Props as the page's: { code, lang, codeblock: { title, className, ...attributes } }
export function DynamicCodeBlock({ code = '', lang = '', codeblock = {} }) {
  const { title, className, ...attributeList } = codeblock ?? {};
  return (
    <figure className={`dmt-code-block${className ? ` ${className}` : ''}`} data-language={lang || undefined} {...attributeList}>
      {title ? <figcaption className="dmt-code-block-title">{title}</figcaption> : null}
      <pre className="dmt-code-block-lines"><code>{String(code ?? '')}</code></pre>
    </figure>
  );
}

// The body of a document of a page (fumadocs' DocsBody), which react-doc's asset preview draws an item
// in (reached from the component Code, through its asset panel): an app has no document around it, so
// it is a plain block holding what is given
export function DocsBody({ children, className = '', ...rest }) {
  return <div className={className} {...rest}>{children}</div>;
}
