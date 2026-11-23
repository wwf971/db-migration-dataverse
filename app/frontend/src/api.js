// The client of the api registry over http (doc/dmt_impl_api.md#transports). In the app, the main
// process says where the backend is (window.dmtApp); in a browser, the url does:
// ?backend=http://127.0.0.1:{port}&token={token}
let backendPromise = null;

export class ApiError extends Error {
  constructor(code, message, data) {
    super(message);
    this.code = code;
    this.data = data;
  }
}

// what an api was asked with, for a person to read when it failed: every value of a key naming a secret masked
const SECRET_KEY = /password|secret|token|credential/i;
export function paramMasked(value, key = '') {
  if (SECRET_KEY.test(key) && value !== undefined && value !== null && value !== '') return '••••';
  if (Array.isArray(value)) return value.map((one) => paramMasked(one));
  if (value && typeof value === 'object') return Object.fromEntries(Object.entries(value).map(([name, one]) => [name, paramMasked(one, name)]));
  return value;
}

// in the app the answer comes once the backend is ready, or as { error } when it could not start;
// isRetry asks again after such an answer
export function backendGet(isRetry = false) {
  if (!backendPromise || isRetry) {
    backendPromise = (async () => {
      // the app answers { code, message, data }: where the backend is, or why it did not start
      if (window.dmtApp) {
        const answer = await window.dmtApp.backend();
        return answer.code === 0 ? answer.data : { error: answer.message };
      }
      const query = new URLSearchParams(window.location.search);
      return { url: query.get('backend') || 'http://127.0.0.1:45300', token: query.get('token') || '' };
    })();
  }
  return backendPromise;
}

export async function apiCall(name, param = {}) {
  const backend = await backendGet();
  let answer;
  try {
    const response = await fetch(`${backend.url}/api/${name}`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json', 'X-Dmt-Token': backend.token || '' },
      body: JSON.stringify(param),
    });
    answer = await response.json();
  } catch (error) {
    throw Object.assign(new ApiError(-5, `the backend does not answer (${backend.url}): ${error.message}`), { api: name, param: paramMasked(param) });
  }
  // a refusal says what was asked, so a person can tell where it came from (store.errorNote)
  if (answer.code !== 0) throw Object.assign(new ApiError(answer.code, answer.message, answer.data), { api: name, param: paramMasked(param) });
  return answer.data;
}

export const isApp = () => Boolean(window.dmtApp);
