// The Japanese of the plugins (doc/dmt_core_plugin.md#in-the-app), keyed by the English text: the words of
// the mechanism here, those of each plugin in its own folder (plugins/{plugin}/i18n-ja.js), those of what
// every kind of resource shows the same way in kind/i18n-ja.js.
import { JA_PLUGIN_QUERY, JA_PLUGIN_QUERY_PATTERN_LIST } from './query/i18n-ja.js';
import { JA_PLUGIN_TABLE_COMPARE, JA_PLUGIN_TABLE_COMPARE_PATTERN_LIST } from './table-compare/i18n-ja.js';
import { JA_PLUGIN_MIG_ORDER, JA_PLUGIN_MIG_ORDER_PATTERN_LIST } from './mig-order-planning/i18n-ja.js';
import { JA_PLUGIN_ER_DIAGRAM } from './er-diagram-visualization/i18n-ja.js';
import { JA_PLUGIN_OPTION_SET } from './option-set-listing/i18n-ja.js';
import { JA_KIND } from '../kind/i18n-ja.js';

const JA_PLUGIN_HOST = {
  Plugins: 'プラグイン',
  Plugin: 'プラグイン',
  'Small tools of their own held by this tool: each keeps what it keeps in a folder of its own.': 'このツールが持つ小さな独立ツール。それぞれが専用のフォルダーにデータを保持します。',
  'Small tools of their own this tool holds. Each keeps what it keeps in a folder of its own, apart from everything else here; what it asks of this tool (a database) it names, and goes on when that is gone.':
    'このツールが持つ小さな独立ツールです。それぞれが専用のフォルダーにデータを保持し、ここにある他のものとは切り離されています。このツールから借りるもの（データベース）は名前で参照し、なくなっても動作を続けます。',
  'This tool holds no plugin.': 'このツールにはプラグインがありません。',
  'This build of the app has no panel for this plugin.': 'このビルドには、このプラグインの画面がありません。',
  'No plugin here: it may have been removed.': 'プラグインがありません。削除された可能性があります。',
  'not of this build': 'このビルドにありません',
  '{name} (not here any more)': '{name}（存在しません）',
};

export const JA_PLUGIN = { ...JA_PLUGIN_HOST, ...JA_KIND, ...JA_PLUGIN_QUERY, ...JA_PLUGIN_TABLE_COMPARE, ...JA_PLUGIN_MIG_ORDER, ...JA_PLUGIN_ER_DIAGRAM, ...JA_PLUGIN_OPTION_SET };
// texts of the backend holding a number: [pattern, the Japanese of what it found]
export const JA_PLUGIN_PATTERN_LIST = [
  [/^(\d+) plugins?$/, 'プラグイン $1 個'],
  ...JA_PLUGIN_QUERY_PATTERN_LIST,
  ...JA_PLUGIN_TABLE_COMPARE_PATTERN_LIST,
  ...JA_PLUGIN_MIG_ORDER_PATTERN_LIST,
];
