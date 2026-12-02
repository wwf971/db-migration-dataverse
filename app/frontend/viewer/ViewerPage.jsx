// The page of an exported diagram: a line saying what it is and what it was made of, and the
// scenes filling the window. Its few words are in the language the export was made in.
import { DiagramScenes } from '../src/diagram/DiagramHost.jsx';
import { timeShort } from '@wwf971/react-comp-misc/mui/time-text.js';

const WORD = {
  en: { read: 'read {time}', canvas: 'canvas', version: 'version', optionSets: 'option sets', noOptionSets: 'no option-set list', aside: '{count} global option sets no column uses: in the menu of the path bar', exported: 'exported {time}', error: 'This diagram cannot be shown' },
  ja: { read: '{time} に読み取り', canvas: 'キャンバス', version: 'バージョン', optionSets: '選択肢セット', noOptionSets: '選択肢セットの一覧なし', aside: 'どの列も使用しないグローバル選択肢セット {count} 件：パスバーのメニューにあります', exported: '{time} に出力', error: 'この図は表示できません' },
};

const fill = (text, value) => text.replace(/\{(\w+)\}/g, (all, key) => (key in value ? String(value[key]) : all));

export function ViewerPage({ data, provider, error }) {
  const word = WORD[data?.language] ?? WORD.en;
  if (error) return <div className="dmt-viewer-error"><strong>{word.error}</strong><p>{error}</p></div>;
  const { source } = data;
  const choice = source.choiceList;
  const asideCount = data.choiceAsideList?.length ?? 0;
  return (
    <div className="dmt-viewer">
      <header className="dmt-viewer-head">
        <span className="dmt-viewer-title">{data.database.name}</span>
        <span className="dmt-viewer-sub">{data.canvas.name} · {fill(word.read, { time: timeShort(data.canvas.time) })}</span>
        <span className="dmt-viewer-source" title={source.object}>
          {word.canvas} {source.canvas.key} · {word.version} {source.canvas.versionId}
          {' · '}{choice ? `${word.optionSets} ${choice.key} · ${word.version} ${choice.versionId} · ${fill(word.read, { time: timeShort(choice.time) })}` : word.noOptionSets}
          {' · '}{fill(word.exported, { time: timeShort(data.timeExported) })}
        </span>
        {asideCount > 0 && <span className="dmt-viewer-sub">{fill(word.aside, { count: asideCount })}</span>}
      </header>
      <main className="dmt-viewer-body">
        <DiagramScenes provider={provider} height={600} />
      </main>
    </div>
  );
}
