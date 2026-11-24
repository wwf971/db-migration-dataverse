// Names found by the words typed (components/NameTag.jsx, NameTickList.jsx): what a search of names
// computes, without drawing anything, so a test reads it without a browser.

// the words typed, as they are searched: lower case, set apart by spaces
export const wordListOf = (text) => String(text || '').toLowerCase().split(/\s+/).filter(Boolean);

// every word typed found in the name or in what stands under it
export function nameMatch(item, wordList) {
  if (wordList.length === 0) return true;
  const hay = `${item.name || ''} ${item.sub || ''}`.toLowerCase();
  return wordList.every((word) => hay.includes(word));
}

// the items a search and a filter leave: filter { test(item) } or none
export function nameTickShownList(itemList, text, filter) {
  const wordList = wordListOf(text);
  return itemList.filter((item) => (!filter || filter.test(item)) && nameMatch(item, wordList));
}
