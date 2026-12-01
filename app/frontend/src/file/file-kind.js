// What a path of the app names among the kinds of resource files (doc/dmt_impl_file.md#in-the-app): pure,
// given the kinds as file/kind/list answers them (file-act.js keeps them, and re-exports kindOfPath).
//
//   kindOfPathIn(path, kindList)   { ...kind, key, path, holder? } of the resource a path names, or null

// { kind, key, path, label, container, isExternal } of the resource a path of the app names, the path of
// its page or of what it holds; a held one standing under it (/database/{id}/scope/{s}: the scope, a kind
// with heldUnder, pathPart and holderKindList) before its holder; null when it names none written as a file
export function kindOfPathIn(path, kindList) {
  const text = String(path || '');
  const found = kindList.filter((one) => one.pathPrefix).sort((a, b) => b.pathPrefix.length - a.pathPrefix.length).find((one) => text.startsWith(one.pathPrefix));
  if (!found) return null;
  const [key, ...restList] = text.slice(found.pathPrefix.length).split('/');
  if (!key) return null;
  const rest = `/${restList.join('/')}`;
  for (const held of kindList.filter((one) => one.heldUnder && (one.holderKindList ?? []).includes(found.kind))) {
    if (!rest.startsWith(held.pathPart)) continue;
    const own = rest.slice(held.pathPart.length).split('/')[0];
    if (own) return { ...held, key: `${key}${held.heldUnder}${own}`, path: `${found.pathPrefix}${key}${held.pathPart}${own}`, holder: key };
  }
  return { ...found, key, path: `${found.pathPrefix}${key}` };
}
