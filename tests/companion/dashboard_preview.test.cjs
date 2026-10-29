const assert = require('node:assert/strict');
const {test} = require('node:test');
const {readFileSync} = require('node:fs');
const {resolve} = require('node:path');
const vm = require('node:vm');
const bootstrap = readFileSync(resolve(__dirname, '../../web/observatory/assets/dashboard.js'), 'utf8');

for (const page of ['01-task-atlas', '02-interaction-lens', '03-value-frontier',
  '04-comparison-lab', '05-plugin-companion', '06-community-experience']) {
  test(`${page} retains source context when opening the consolidated dashboard`, () => {
    let destination;
    vm.runInNewContext(bootstrap, {
      document: {body: {dataset: {view: page}}},
      location: {search: '?mode=actual&source=personal', hash: '#details', replace: value => {destination = value;}},
    });
    assert.equal(destination, '/observatory/index.html?mode=actual&source=personal#details');
  });
}
