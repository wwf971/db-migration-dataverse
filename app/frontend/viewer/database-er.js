// The ER diagram of a canvas made by a scan (doc/dmt_impl_plugin_er_diagram_html.md#what-is-drawn):
// the scenes the app draws of such a canvas (view/Canvas.jsx, CanvasLook), from the items the export
// wrote into the page. Global option sets of the option-set list that no column of the canvas uses
// are not cards of the diagram (they would outnumber its tables): each is a scene of its own, listed
// in the menu of the path bar beside the tables, drawn by a second provider over them alone.
import { migrationModelBuild } from '@react-doc/package/cloud-dev-vis/comp-mdx/power-platform/migration/MigrationData.js';
import { migrationDbProviderBuild } from '@react-doc/package/cloud-dev-vis/comp-mdx/power-platform/migration/MigrationScenes.js';

export const ER_ROOT = '/er';
// as a canvas made by a scan is drawn in the app (view/Canvas.jsx)
const COLUMN_COUNT_MAX = 12;
const TABLE_COUNT_MAX = 40;

function modelOf(data, itemList) {
  const model = migrationModelBuild('canvas', itemList);
  model.system = { ...model.system, source: { id: data.db, name: data.database.name } };
  return model;
}

export function databaseErProviderBuild(data) {
  const option = { root: ER_ROOT, label: data.canvas.name, title: `${data.canvas.name} — ${data.database.name}`, erColumnCountMax: COLUMN_COUNT_MAX,
    erTableCountMax: TABLE_COUNT_MAX, isChoiceLocalShown: true, signature: `${data.exportId}` };
  const main = migrationDbProviderBuild(modelOf(data, data.itemList), data.db, option);
  const asideList = data.choiceAsideList ?? [];
  if (!asideList.length) return main;
  const aside = migrationDbProviderBuild(modelOf(data, asideList), data.db, option);
  const asidePathSet = new Set(asideList.map((item) => `${ER_ROOT}/${item.data.logical}`));
  const isAside = (path) => asidePathSet.has(path);
  return {
    ...main,
    labelGet: (path) => (isAside(path) ? aside.labelGet(path) : main.labelGet(path)),
    childListGet: (path) => {
      if (path === ER_ROOT) return [...main.childListGet(path), ...aside.childListGet(path)];
      return isAside(path) ? [] : main.childListGet(path);
    },
    sceneGet: (path) => (isAside(path) ? aside.sceneGet(path) : main.sceneGet(path)),
  };
}
