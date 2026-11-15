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
    throw new ApiError(-5, `the backend does not answer (${backend.url}): ${error.message}`);
  }
  if (answer.code !== 0) throw new ApiError(answer.code, answer.message, answer.data);
  return answer.data;
}

export const isApp = () => Boolean(window.dmtApp);
