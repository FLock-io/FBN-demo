const assert = require('node:assert/strict');
const {test} = require('node:test');
const {readFileSync} = require('node:fs');
const {resolve} = require('node:path');
const vm = require('node:vm');
const bootstrap = readFileSync(resolve(__dirname, '../../web/shared/redirect.js'), 'utf8');
for (const page of ['01-task-atlas', '02-interaction-lens', '03-value-frontier',
  '04-comparison-lab', '05-plugin-companion', '06-community-experience']) {
  test(`${page} retains source context when opening the consolidated dashboard`, () => {
    let destination;
    vm.runInNewContext(bootstrap, {
      URLSearchParams, document: {getElementById: () => null},
      location: {pathname: `/observatory/${page}.html`, search: '?mode=actual&source=personal', hash: '#details', replace: value => {destination = value;}},
    });
    assert.equal(destination, '/observatory/index.html?mode=actual&source=personal#details');
  });
}
test('old summary and analytics links retain their query and destination', () => {
  for (const [pathname, expected] of [['/plugin.html','/batch-review/index.html?mode=actual#details'],
    ['/task-analytics.html','/?mode=actual&configure=1#details']]) {
    let destination;
    vm.runInNewContext(bootstrap, {URLSearchParams, document: {getElementById: () => null},
      location: {pathname, search: '?mode=actual', hash: '#details', replace: value => {destination = value;}}});
    assert.equal(destination, expected);
  }
});
