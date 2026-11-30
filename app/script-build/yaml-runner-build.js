// The runner of react-doc's yaml utilities, bundled into one file (doc/dmt_impl_yaml_text.md): the backend
// writes a yaml file a person may edit through it, keeping their comments and layout
// (backend/dmt/util/yaml_text.py). The packaged app ships neither react-doc nor node_modules, so the
// runner (react-doc's main/frontend/plugin/doc-yaml-runner.ts) is bundled by esbuild with the yaml
// library inside, the app's own copy (as the renderer's build dedupes it), into
//
//   build/yaml-runner/yaml-runner.cjs     what the backend finds from the source of the repository,
//                                         and what the packaged app carries (resources/yaml-runner/)
//
// usage: node script-build/yaml-runner-build.js        (run-build.js runs it before packaging)
const fs = require('node:fs');
const path = require('node:path');
const { reactDocLocate } = require('./app-config.js');

const APP_DIR = path.join(__dirname, '..');
const OUTPUT_FILE = path.join(APP_DIR, 'build', 'yaml-runner', 'yaml-runner.cjs');

function yamlRunnerBuild({ outputFile = OUTPUT_FILE } = {}) {
  const reactDoc = reactDocLocate();
  const entry = path.join(reactDoc, 'main', 'frontend', 'plugin', 'doc-yaml-runner.ts');
  if (!fs.existsSync(entry)) throw new Error(`react-doc has no yaml runner at ${entry}: its checkout is older than this app expects`);
  const esbuild = require('esbuild');
  fs.mkdirSync(path.dirname(outputFile), { recursive: true });
  esbuild.buildSync({
    entryPoints: [entry],
    outfile: outputFile,
    bundle: true,
    platform: 'node',
    format: 'cjs',
    target: 'node18',
    // the app's copy of yaml, whichever folder react-doc's sources are in
    alias: { yaml: path.dirname(require.resolve('yaml/package.json', { paths: [APP_DIR] })) },
    banner: { js: '// bundled by db-migration-tool script-build/yaml-runner-build.js from react-doc main/frontend/plugin/doc-yaml-runner.ts' },
    logLevel: 'warning',
  });
  return outputFile;
}

if (require.main === module) {
  console.log(`yaml runner: ${path.relative(APP_DIR, yamlRunnerBuild())}`);
}

module.exports = { yamlRunnerBuild, OUTPUT_FILE };
