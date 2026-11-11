// How a person names the environment of a connection of a Microsoft account, read from whatever
// they typed or pasted (doc/dmt_impl_connection.md#signing-in-with-a-microsoft-account; the backend
// reads the same forms: environment_hint_of). The form says back what it took the text for.
//
//   environmentRead(text) -> { kind, value, id?, label, note }
//     kind    empty | id | portal | url | unknown
//     value   what the connection keeps: the id, or the url of the database; '' when empty or unknown
//     id      the id found in the text, to be shown apart
const GUID = '[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12}';
const ID_ALONE = new RegExp(`^(Default-)?${GUID}$`, 'i');
const ID_IN_ADDRESS = new RegExp(`/environments?/((?:Default-)?${GUID})`, 'i');
const HOST = /^(?:https?:\/\/)?([a-z0-9-]+(?:\.[a-z0-9-]+)+)(?::\d+)?(?:\/[^\s]*)?$/i;

export function environmentRead(input) {
  const text = String(input ?? '').trim().replace(/^["'<]+|["'>]+$/g, '');
  if (!text) return { kind: 'empty', value: '', label: 'Not named', note: 'It is chosen from the environments the account sees, once the account is connected.' };
  if (ID_ALONE.test(text)) {
    return { kind: 'id', value: text.toLowerCase().replace(/^default-/, 'Default-'), id: text, label: 'Environment id', note: 'The database of this environment is found when the account connects. The id of its organization is taken the same way.' };
  }
  const inAddress = text.match(ID_IN_ADDRESS);
  if (inAddress) return { kind: 'portal', value: inAddress[1], id: inAddress[1], label: 'Address of a portal, with the environment id', note: 'Only the id is kept; the database of this environment is found when the account connects.' };
  const host = text.match(HOST);
  if (host && /\.dynamics\.[a-z.]+$/i.test(host[1])) {
    return { kind: 'url', value: `https://${host[1].toLowerCase()}`, label: 'Url of the database', note: `Kept as https://${host[1].toLowerCase()}.` };
  }
  return { kind: 'unknown', value: '', label: 'Not recognised', note: 'An environment id looks like 0b6f2c4e-1d3a-4c5b-9e8f-7a6b5c4d3e2f; the url of a database like https://org.crm5.dynamics.com.' };
}
