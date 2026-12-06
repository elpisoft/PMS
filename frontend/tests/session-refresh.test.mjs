/**
 * Session refresh and print preview requests (print remediation Release 1 follow-up, 2026-12-05).
 *
 * Runs the real `src/lib/axios.ts`, `printDocument.ts` and the two print API modules (loaded through Vite, so the `@/`
 * alias and `import.meta.env` work) on the installed axios. Only the network is replaced: `FakeBackend` is an axios
 * adapter that behaves like the backend's SimpleJWT settings (access tokens expire; every refresh rotates the
 * refresh token and blacklists the old one, which is then refused with 401).
 *
 * Run from `frontend/`: `npm test`. Tokens here are placeholder strings, not real credentials.
 */
import { after, before, beforeEach, describe, test } from 'node:test';
import assert from 'node:assert/strict';
import { fileURLToPath } from 'node:url';
import axios, { AxiosError } from 'axios';
import { createServer } from 'vite';

// ── Browser globals the modules read ──────────────────────────────────────────
class MemoryStorage {
  #items = new Map();
  getItem(key) { return this.#items.has(key) ? this.#items.get(key) : null; }
  setItem(key, value) { this.#items.set(key, String(value)); }
  removeItem(key) { this.#items.delete(key); }
  clear() { this.#items.clear(); }
}
const storage = new MemoryStorage();
Object.defineProperty(globalThis, 'localStorage', { value: storage, configurable: true, writable: true });
const fakeWindow = { location: { href: 'http://localhost:3000/clinical-notes/7', hostname: 'localhost' } };
Object.defineProperty(globalThis, 'window', { value: fakeWindow, configurable: true, writable: true });

const sleep = (ms) => new Promise((resolve) => setTimeout(resolve, ms));

// ── Fake backend ──────────────────────────────────────────────────────────────
const NOTE_PATH = '/clinical-templates/notes/7/print_note_html/';
const INVOICE_PATH = '/invoices/3/print/';
const HTML = '<!DOCTYPE html><html><head><title>Print</title></head><body>Synthetic document</body></html>';

class FakeBackend {
  reset() {
    this.serial = 0;
    this.requests = [];        // every request: { method, url, auth }
    this.validAccess = new Set();
    this.validRefresh = new Set();
    this.blacklisted = new Set();
    this.refreshDelayMs = 0;
    this.refreshFailure = null; // 'network' | 'server' | 'no-access'
    this.onRefresh = null;      // hook run when a refresh arrives, before it is answered
    this.routes = new Map();
    this.route(NOTE_PATH, () => this.html());
    this.route(INVOICE_PATH, () => this.html());
    this.route('/patients/', () => this.json(200, { results: [{ id: 1, role: 'ADMIN' }] }));
  }

  issue() {
    this.serial += 1;
    const access = `access-${this.serial}`;
    const refresh = `refresh-${this.serial}`;
    this.validAccess.add(access);
    this.validRefresh.add(refresh);
    return { access, refresh };
  }

  route(path, handler, { authenticated = true } = {}) {
    this.routes.set(path, { handler, authenticated });
  }

  html() { return { status: 200, data: HTML, headers: { 'content-type': 'text/html; charset=utf-8' } }; }
  json(status, body) { return { status, data: JSON.stringify(body), headers: { 'content-type': 'application/json' } }; }

  get refreshes() { return this.requests.filter((r) => r.url.endsWith('/auth/token/refresh/')); }
  calls(path) { return this.requests.filter((r) => r.url.endsWith(path)); }

  adapter = async (config) => {
    const url = axios.getUri(config);
    const auth = config.headers?.Authorization ?? config.headers?.get?.('Authorization') ?? null;
    this.requests.push({ method: config.method, url, auth });
    if (this.requests.length > 50) throw new Error('more than 50 requests in one test: retry loop?');
    await sleep(0);

    if (url.endsWith('/auth/token/refresh/')) return this.refresh(config);

    const route = [...this.routes.entries()].find(([path]) => url.endsWith(path));
    if (!route) return this.respond(config, this.json(404, { detail: 'Not found.' }));
    const [, { handler, authenticated }] = route;
    const token = typeof auth === 'string' ? auth.replace(/^Bearer /, '') : null;
    const result = await handler({ config, token });
    if (authenticated && !this.validAccess.has(token)) {
      return this.respond(config, this.json(401, { detail: 'Given token not valid for any token type', code: 'token_not_valid' }));
    }
    return this.respond(config, result);
  };

  async refresh(config) {
    const sent = JSON.parse(config.data).refresh;
    if (this.onRefresh) await this.onRefresh(sent);
    if (this.refreshDelayMs) await sleep(this.refreshDelayMs);
    if (this.refreshFailure === 'network') throw new AxiosError('Network Error', AxiosError.ERR_NETWORK, config, {});
    if (this.refreshFailure === 'server') return this.respond(config, this.json(500, { detail: 'Server error.' }));
    if (!this.validRefresh.has(sent) || this.blacklisted.has(sent)) {
      return this.respond(config, this.json(401, { detail: 'Token is blacklisted', code: 'token_not_valid' }));
    }
    if (this.refreshFailure === 'no-access') return this.respond(config, this.json(200, {}));
    this.blacklisted.add(sent); // ROTATE_REFRESH_TOKENS + BLACKLIST_AFTER_ROTATION
    const { access, refresh } = this.issue();
    return this.respond(config, this.json(200, { access, refresh }));
  }

  respond(config, { status, data, headers }) {
    const response = { data, status, statusText: String(status), headers, config, request: {} };
    if (config.validateStatus && !config.validateStatus(status)) {
      const code = status >= 500 ? AxiosError.ERR_BAD_RESPONSE : AxiosError.ERR_BAD_REQUEST;
      throw new AxiosError(`Request failed with status code ${status}`, code, config, {}, response);
    }
    return response;
  }
}

const backend = new FakeBackend();

// ── App modules ───────────────────────────────────────────────────────────────
let server;
let axiosInstance;
let printDocument;
let getPrintNoteHtml;
let billingApi;
let toastCalls;

/** `react-hot-toast` needs a DOM; the modules under test only call `toast.error`, so it is replaced by a recorder. */
const toastStub = {
  name: 'test-toast-stub',
  enforce: 'pre',
  resolveId: (id) => (id === 'react-hot-toast' ? '\0test-toast-stub' : null),
  load: (id) => (id === '\0test-toast-stub'
    ? 'export const toastCalls = []; const toast = { error: (m) => toastCalls.push(m), success: () => {} }; export default toast;'
    : null),
};

before(async () => {
  server = await createServer({
    root: fileURLToPath(new URL('..', import.meta.url)),
    logLevel: 'silent',
    appType: 'custom',
    plugins: [toastStub],
    ssr: { noExternal: ['react-hot-toast'] },
    server: { middlewareMode: true, hmr: false, ws: false, open: false },
  });
  ({ toastCalls } = await server.ssrLoadModule('react-hot-toast'));
  axiosInstance = (await server.ssrLoadModule('/src/lib/axios.ts')).default;
  printDocument = await server.ssrLoadModule('/src/components/print/printDocument.ts');
  ({ getPrintNoteHtml } = await server.ssrLoadModule('/src/features/clinical-template/clinical-templates.api.ts'));
  ({ billingApi } = await server.ssrLoadModule('/src/features/billing/billing.api.ts'));
  axiosInstance.defaults.adapter = backend.adapter; // app requests
  axios.defaults.adapter = backend.adapter;         // the refresh call uses the global axios
});

after(async () => { await server?.close(); });

/** Signed-in state as `setAuth` leaves it: the two token keys plus the persisted Zustand store. */
const signIn = ({ access, refresh }) => {
  storage.clear();
  storage.setItem('access_token', access);
  storage.setItem('refresh_token', refresh);
  storage.setItem('user', JSON.stringify({ id: 1 }));
  storage.setItem('auth-storage', JSON.stringify({ state: { user: { id: 1 }, tokens: { access, refresh }, isAuthenticated: true }, version: 0 }));
};
const persistedTokens = () => JSON.parse(storage.getItem('auth-storage'))?.state?.tokens;
const signInExpired = () => {
  const tokens = backend.issue();
  backend.validAccess.delete(tokens.access); // the access token has expired; the refresh token is still valid
  signIn(tokens);
  return tokens;
};

const printKind = async (promise) => {
  const error = await promise.then(() => null, (e) => e);
  assert.ok(error instanceof printDocument.PrintDocumentError, `expected a PrintDocumentError, got ${error}`);
  return error.kind;
};

const assertNoTokenInAnyUrl = () => {
  const tokens = [...backend.validAccess, ...backend.validRefresh];
  for (const { url } of backend.requests) {
    assert.ok(!/[?&]token=/.test(url), `token parameter in ${url}`);
    for (const token of tokens) assert.ok(!url.includes(token), `token value in ${url}`);
  }
};

const assertSignedOut = () => {
  for (const key of ['access_token', 'refresh_token', 'user', 'auth-storage']) assert.equal(storage.getItem(key), null, key);
  assert.equal(fakeWindow.location.href, '/login');
};

beforeEach(() => {
  backend.reset();
  storage.clear();
  fakeWindow.location.href = 'http://localhost:3000/clinical-notes/7';
});

// ── Tests ─────────────────────────────────────────────────────────────────────
describe('normal authenticated preview', () => {
  test('a valid access token opens the note preview with the header, never in the URL', async () => {
    const tokens = backend.issue();
    signIn(tokens);
    assert.equal(await getPrintNoteHtml(7), HTML);
    assert.deepEqual(backend.requests.map((r) => r.auth), [`Bearer ${tokens.access}`]);
    assert.equal(backend.refreshes.length, 0);
    assertNoTokenInAnyUrl();
  });

  test('a valid access token opens the invoice preview', async () => {
    const tokens = backend.issue();
    signIn(tokens);
    assert.equal(await billingApi.printHtml(3), HTML);
    assert.deepEqual(backend.calls(INVOICE_PATH).map((r) => r.auth), [`Bearer ${tokens.access}`]);
    assertNoTokenInAnyUrl();
  });
});

describe('silent session refresh', () => {
  test('an expired access token is refreshed once and the first note preview attempt succeeds', async () => {
    const old = signInExpired();
    assert.equal(await getPrintNoteHtml(7), HTML); // axios 1.13.3 alone resolved with the request config here

    assert.equal(backend.refreshes.length, 1);
    const fresh = { access: storage.getItem('access_token'), refresh: storage.getItem('refresh_token') };
    assert.notEqual(fresh.access, old.access);
    assert.ok(backend.validAccess.has(fresh.access));
    assert.deepEqual(backend.calls(NOTE_PATH).map((r) => r.auth), [`Bearer ${old.access}`, `Bearer ${fresh.access}`]);
    assertNoTokenInAnyUrl();
  });

  test('the same holds for the invoice preview', async () => {
    const old = signInExpired();
    assert.equal(await billingApi.printHtml(3), HTML);
    assert.equal(backend.refreshes.length, 1);
    assert.deepEqual(backend.calls(INVOICE_PATH).map((r) => r.auth), [`Bearer ${old.access}`, `Bearer ${storage.getItem('access_token')}`]);
  });

  test('the rotated refresh token is stored in both places, so the next refresh still works', async () => {
    const old = signInExpired();
    await getPrintNoteHtml(7);
    const rotated = storage.getItem('refresh_token');
    assert.notEqual(rotated, old.refresh, 'the refresh token returned by the server must replace the blacklisted one');
    assert.deepEqual(persistedTokens(), { access: storage.getItem('access_token'), refresh: rotated });

    backend.validAccess.delete(storage.getItem('access_token')); // ten hours later the new access token expires too
    assert.equal(await getPrintNoteHtml(7), HTML);
    assert.equal(backend.refreshes.length, 2);
    assert.notEqual(fakeWindow.location.href, '/login');
  });
});

describe('refresh failures', () => {
  test('an expired or blacklisted refresh token ends the session: no retry, sign-in page', async () => {
    const old = signInExpired();
    backend.blacklisted.add(old.refresh);
    assert.equal(await printKind(getPrintNoteHtml(7)), 'session');
    assert.equal(backend.refreshes.length, 1);
    assert.equal(backend.calls(NOTE_PATH).length, 1);
    assertSignedOut();
  });

  test('a refresh answer without an access token is a failed refresh, not a token', async () => {
    signInExpired();
    backend.refreshFailure = 'no-access';
    assert.equal(await printKind(getPrintNoteHtml(7)), 'session');
    assert.equal(backend.calls(NOTE_PATH).length, 1, 'never retried with "Bearer undefined"');
    assert.ok(backend.requests.every((r) => r.auth !== 'Bearer undefined'));
    assertSignedOut();
  });

  test('a network failure during refresh keeps the session and shows a retryable network error', async () => {
    const old = signInExpired();
    backend.refreshFailure = 'network';
    const kind = await printKind(getPrintNoteHtml(7));
    assert.equal(kind, 'network');
    assert.ok(printDocument.canRetryPrint(kind));
    assert.equal(storage.getItem('refresh_token'), old.refresh);
    assert.notEqual(fakeWindow.location.href, '/login');

    backend.refreshFailure = null; // connection back: Try again works
    assert.equal(await getPrintNoteHtml(7), HTML);
  });

  test('a refresh endpoint error keeps the session and shows a retryable server error', async () => {
    const old = signInExpired();
    backend.refreshFailure = 'server';
    const kind = await printKind(getPrintNoteHtml(7));
    assert.equal(kind, 'server');
    assert.ok(printDocument.canRetryPrint(kind));
    assert.equal(storage.getItem('refresh_token'), old.refresh);
    assert.notEqual(fakeWindow.location.href, '/login');
  });

  test('errors from a failed refresh never carry the refresh token to the caller', async () => {
    for (const failure of ['network', 'server', 'refused']) {
      backend.reset();
      const old = signInExpired();
      if (failure === 'refused') backend.blacklisted.add(old.refresh);
      else backend.refreshFailure = failure;
      const error = await axiosInstance.get('/patients/').then(() => null, (e) => e);
      assert.ok(axios.isAxiosError(error), failure);
      assert.ok(error.config.url.endsWith('/patients/'), `${failure}: reported on the caller's own request`);
      const seen = JSON.stringify({ message: error.message, config: error.config, data: error.response?.data });
      assert.ok(!seen.includes(old.refresh), `${failure}: refresh token in the error`);
    }
  });

  test('a repeated 401 after a successful refresh is final: one refresh, one retry, no loop', async () => {
    signInExpired();
    backend.route(NOTE_PATH, () => backend.json(401, { detail: 'User is inactive', code: 'user_inactive' }), { authenticated: false });
    assert.equal(await printKind(getPrintNoteHtml(7)), 'session');
    assert.equal(backend.refreshes.length, 1);
    assert.equal(backend.calls(NOTE_PATH).length, 2);
  });

  test('a 401 with no refresh token stored is passed on without a refresh (unchanged)', async () => {
    const old = signInExpired();
    storage.removeItem('refresh_token');
    storage.setItem('auth-storage', JSON.stringify({ state: { tokens: { access: old.access } } }));
    assert.equal(await printKind(getPrintNoteHtml(7)), 'session');
    assert.equal(backend.refreshes.length, 0);
    assert.notEqual(fakeWindow.location.href, '/login');
  });
});

describe('concurrent requests', () => {
  test('several requests that meet an expired token share one refresh and all use the new token', async () => {
    const old = signInExpired();
    backend.refreshDelayMs = 20;
    const results = await Promise.all([
      getPrintNoteHtml(7),
      billingApi.printHtml(3),
      axiosInstance.get('/patients/'),
      axiosInstance.get('/patients/'),
      getPrintNoteHtml(7),
    ]);
    assert.equal(results[0], HTML);
    assert.equal(results[1], HTML);
    assert.equal(results[2].status, 200);
    assert.equal(backend.refreshes.length, 1);
    const fresh = storage.getItem('access_token');
    const retries = backend.requests.filter((r) => !r.url.endsWith('/auth/token/refresh/') && r.auth !== `Bearer ${old.access}`);
    assert.equal(retries.length, 5);
    assert.ok(retries.every((r) => r.auth === `Bearer ${fresh}`));
    assert.deepEqual(persistedTokens(), { access: fresh, refresh: storage.getItem('refresh_token') });
    assert.notEqual(fakeWindow.location.href, '/login');
  });

  test('a 401 that arrives after the refresh finished is retried with the new token, without a second refresh', async () => {
    signInExpired();
    backend.route('/slow/', async () => { await sleep(40); return backend.json(200, { ok: true }); });
    const slow = axiosInstance.get('/slow/');   // sent with the expired token; its 401 comes back late
    await sleep(5);
    await getPrintNoteHtml(7);                  // meets the 401 first and refreshes
    assert.equal((await slow).data.ok, true);
    assert.equal(backend.refreshes.length, 1);
  });

  test('another tab that rotated the tokens first does not log this tab out', async () => {
    const old = signInExpired();
    const otherTab = backend.issue();
    backend.blacklisted.add(old.refresh); // the other tab's refresh used it
    backend.onRefresh = async () => {     // and stored its new pair while this tab's refresh was in flight
      storage.setItem('access_token', otherTab.access);
      storage.setItem('refresh_token', otherTab.refresh);
    };
    assert.equal(await getPrintNoteHtml(7), HTML);
    assert.equal(backend.calls(NOTE_PATH).at(-1).auth, `Bearer ${otherTab.access}`);
    assert.equal(storage.getItem('refresh_token'), otherTab.refresh);
    assert.notEqual(fakeWindow.location.href, '/login');
  });
});

describe('regression', () => {
  test('normal JSON requests still work and legacy role codes are still normalised', async () => {
    signIn(backend.issue());
    const response = await axiosInstance.get('/patients/');
    assert.equal(response.status, 200);
    assert.equal(response.data.results[0].role, 'OWNER');
  });

  test('JSON returned after a silent refresh is the real response, normalised', async () => {
    signInExpired();
    const response = await axiosInstance.get('/patients/');
    assert.equal(response.status, 200);
    assert.equal(response.data.results[0].role, 'OWNER');
  });

  test('permission, not-found and server errors pass through unchanged, with no refresh', async () => {
    signIn(backend.issue());
    for (const [status, kind] of [[403, 'forbidden'], [404, 'not_found'], [500, 'server']]) {
      backend.route(NOTE_PATH, () => backend.json(status, { detail: 'server text that must not be shown' }));
      assert.equal(await printKind(getPrintNoteHtml(7)), kind);
    }
    assert.equal(backend.refreshes.length, 0);
  });

  test('the subscription-ended 403 is still rejected as before', async () => {
    signIn(backend.issue());
    backend.route('/patients/', () => backend.json(403, { detail: 'Your subscription has ended. Please renew.' }));
    toastCalls.length = 0;
    const error = await axiosInstance.get('/patients/').then(() => null, (e) => e);
    assert.equal(error?.response?.status, 403);
    assert.deepEqual(toastCalls, ['Your subscription has ended. Please renew.']);
    assert.equal(backend.refreshes.length, 0);
  });

  test('a request with no stored token is sent without an Authorization header', async () => {
    backend.route('/public/', () => backend.json(200, { ok: true }), { authenticated: false });
    await axiosInstance.get('/public/');
    assert.equal(backend.requests[0].auth, null);
  });

  test('closing the preview during a refresh cancels the preview request; the refresh still completes', async () => {
    const old = signInExpired();
    backend.refreshDelayMs = 30;
    const controller = new AbortController();
    const pending = getPrintNoteHtml(7, controller.signal);
    await sleep(5);
    controller.abort();
    const error = await pending.then(() => null, (e) => e);
    assert.ok(axios.isCancel(error), `expected a cancel, got ${error}`);
    assert.equal(backend.calls(NOTE_PATH).length, 1, 'the retry is not sent');
    assert.notEqual(storage.getItem('access_token'), old.access);
    assert.notEqual(fakeWindow.location.href, '/login');
  });
});
