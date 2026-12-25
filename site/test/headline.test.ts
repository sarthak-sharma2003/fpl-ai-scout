import assert from 'node:assert/strict';
import test from 'node:test';
import { longestWord } from '../src/lib/fit.ts';
import { headline } from '../src/lib/headline.ts';

const say = (week: Parameters<typeof headline>[0]) => headline(week).join('');

test('the headline is the one decision of the week', () => {
  assert.equal(say({ ins: [] }), 'No transfers');
  assert.equal(say({ ins: ['Saka'] }), 'Saka in');
  assert.equal(say({ ins: ['Saka', 'Palmer', 'Isak'] }), '3 transfers');
  assert.equal(say({ over: true, chip: 'wildcard', ins: ['Saka'] }), 'Season over');
});

test('a chip beats the transfers made with it', () => {
  assert.equal(say({ chip: 'wildcard', ins: ['Saka', 'Palmer'] }), 'Wildcard');
  assert.equal(say({ chip: '3xc', ins: ['Saka'] }), 'Triple Captain');
  assert.equal(say({ chip: 'newchip', ins: [] }), 'newchip');
});

test('the longest part of a name', () => {
  assert.equal(longestWord('Dewsbury-Hall'), 9);
  assert.equal(longestWord('Van den Berg'), 4);
  assert.equal(longestWord('B.Fernandes'), 11);
});
