import assert from 'node:assert/strict';
import { after, before, test } from 'node:test';
import { createServer } from 'vite';

// The numbers of NumberField (components/number-value.js): kept on their step and bounds, the text
// typed read, where a step or a drag starts from an empty field, how far a drag goes.
let server, numberNormalize, numberTextRead, numberBaseOf, numberDragValue;
before(async () => {
  server = await createServer({ configFile: 'frontend/vite.config.mjs', server: { middlewareMode: true, ws: false }, appType: 'custom' });
  ({ numberNormalize, numberTextRead, numberBaseOf, numberDragValue } = await server.ssrLoadModule('@wwf971/react-comp-misc/mui/number-value.js'));
});
after(async () => { await server?.close(); });

test('a number is kept on its step, with its decimals, and within its bounds', () => {
  assert.equal(numberNormalize(7, { min: 1, max: 16 }), 7);
  assert.equal(numberNormalize(40, { min: 1, max: 16 }), 16);
  assert.equal(numberNormalize(-3, { min: 1 }), 1);
  assert.equal(numberNormalize(0.1 + 0.2, { step: 0.1 }), 0.3, 'no float noise');
  assert.equal(numberNormalize(1.26, { step: 0.05 }), 1.25);
  assert.equal(numberNormalize(2.6), 3, 'a step of 1 when none is given');
  assert.equal(numberNormalize('12'), 12, 'a text of a number');
  assert.equal(numberNormalize('x'), 0);
});

test('the text typed: a number, empty where a field may be, else nothing (the field goes back)', () => {
  assert.equal(numberTextRead(' 1,500 '), 1500);
  assert.equal(numberTextRead('2.5'), 2.5);
  assert.equal(numberTextRead(''), null, 'not empty: back to what it was');
  assert.equal(numberTextRead('', { isEmptyAllowed: true }), '');
  assert.equal(numberTextRead('ten'), null);
});

test('a step or a drag from an empty field starts at the default it shows', () => {
  assert.equal(numberBaseOf(5, '8', 1), 5);
  assert.equal(numberBaseOf('', '8', 1), 8);
  assert.equal(numberBaseOf('', '', 1), 1);
  assert.equal(numberBaseOf(null, undefined, undefined), 0);
  assert.equal(numberBaseOf('', 'many', 2), 2, 'a default that is no number');
});

test('a drag sideways: a step every 8 pixels, on the step and within the bounds', () => {
  assert.equal(numberDragValue(4, 0, { step: 1 }), 4);
  assert.equal(numberDragValue(4, 17, { step: 1 }), 6);
  assert.equal(numberDragValue(4, -24, { step: 1, min: 2 }), 2);
  assert.equal(numberDragValue(1.5, 16, { step: 0.5 }), 2.5);
  assert.equal(numberDragValue(10, 800, { step: 1, max: 16 }), 16);
});
