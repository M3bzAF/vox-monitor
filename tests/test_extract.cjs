/* A dependency-free simulated DOM based on the inspected VOX markup.
   This tests the extraction function itself, not real browser accessibility. */
const assert = require('node:assert/strict');
const fs = require('node:fs');
const vm = require('node:vm');
const path = require('node:path');

const href = '/showtimes?c=city-centre-almaza&c=mall-of-egypt&m=avengers-doomsday-infinity-vision&d=20261224';
const anchor = { getAttribute: () => href };
const row1 = {tagName: 'LI', querySelector: s => s === 'span' ? {textContent: 'Today'} : null};
const row2 = {tagName: 'LI', querySelector: s => s === 'a[href]' ? anchor : null};
function show(time, id, disabled) {
  return {
    textContent: time,
    classList: { contains: name => disabled && name === 'unavailable' },
    getAttribute: name => name === 'href' ? '/booking/' + id : null,
  };
}
const secondList = {tagName: 'OL', nextElementSibling: null, querySelectorAll: () => [show('7:00pm', '0028-100', true)]};
const heading2 = {tagName: 'H3', textContent: 'Mall of Egypt', nextElementSibling: secondList};
const firstList = {tagName: 'OL', nextElementSibling: heading2, querySelectorAll: () => [show('12:00pm', '0047-100', false)]};
const heading1 = {tagName: 'H3', textContent: 'City Centre Almaza', nextElementSibling: firstList};
const movie = {querySelectorAll: () => [heading1, heading2]};
const doc = {
  querySelectorAll: s => s === 'h1' ? [{textContent: 'VIEW TIMES AND BOOK'}] : [{children: [row1, row2]}],
  querySelector: () => movie
};
const code = fs.readFileSync(path.join(__dirname, '..', 'extract.js'), 'utf8');
const output = vm.runInNewContext('(' + code + ')()', {document: doc});
assert.equal(output.movieFound, true);
assert.equal(output.hasHeader, true);
assert.equal(output.calendars[0][0].selected, 'Today');
assert.equal(output.calendars[0][1].href, href);
assert.equal(output.shows.length, 2);
assert.equal(output.shows[0].cinema, 'City Centre Almaza');
assert.equal(output.shows[0].disabled, false);
assert.equal(output.shows[1].cinema, 'Mall of Egypt');
assert.equal(output.shows[1].disabled, true);
console.log('PASS: DOM date and cinema/showtime extraction.');
