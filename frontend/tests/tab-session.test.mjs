/**
 * Tabs and the shared sign-in (client concern 7, 2026-12-25).
 *
 * Runs the real `src/lib/tabSession.ts`, `src/lib/axios.ts`, `src/store/auth.store.ts` and the dialog markup (loaded
 * through Vite). Only the browser is replaced: in-memory `localStorage` and `sessionStorage`, a `window` with a
 * location, a fake `BroadcastChannel` that delivers to other channel objects like the real one, and an axios adapter.
 * The client's report: a signed-in user opened the user manual in a new tab, and the first tab then lost its session.
 * The cause was that every tab with no `sessionStorage` marker wiped the shared tokens, public pages included.
 * These checks cover the rules that replace it. The two-tab behaviour itself is checked in a real browser.
 *
 * Run from `frontend/`: `npm test`. Tokens here are placeholder strings, not real credentials.
 */
import { after, before, beforeEach, describe, test } from 'node:test';
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { fileURLToPath } from 'node:url';
import axios, { AxiosError } from 'axios';
import { createElement } from 'react';
import { renderToStaticMarkup } from 'react-dom/server';
import { createServer } from 'vite';

// ── Browser globals the modules read ──────────────────────────────────────────
class MemoryStorage {
  #items = new Map();
  getItem(key) { return this.#items.has(key) ? this.#items.get(key) : null; }
  setItem(key, value) { this.#items.set(key, String(value)); }
  removeItem(key) { this.#items.delete(key); }
  clear() { this.#items.clear(); }
  keys() { return [...this.#items.keys()]; }
}
const storage = new MemoryStorage();
const tabStorage = new MemoryStorage(); // sessionStorage: per tab
// `Object.keys(localStorage)` is how the store finds the Diary's remembered filters.
const sharedStorage = new Proxy(storage, {
  // Methods run on the real object: `MemoryStorage` keeps its items in a private field, which a proxy does not have.
  get: (target, key) => { const value = Reflect.get(target, key, target); return typeof value === 'function' ? value.bind(target) : value; },
  ownKeys: () => storage.keys(),
  getOwnPropertyDescriptor: (target, key) => (typeof key === 'string' && storage.keys().includes(key)
    ? { value: storage.getItem(key), enumerable: true, configurable: true } : undefined),
});
Object.defineProperty(globalThis, 'localStorage', { value: sharedStorage, configurable: true, writable: true });
Object.defineProperty(globalThis, 'sessionStorage', { value: tabStorage, configurable: true, writable: true });

const storageListeners = new Set(); // `storage` events: another tab wrote localStorage
const fakeWindow = {
  location: { href: 'http://localhost:3000/dashboard', pathname: '/dashboard', hostname: 'localhost' },
  addEventListener: (type, fn) => { if (type === 'storage') storageListeners.add(fn); },
  removeEventListener: (type, fn) => { if (type === 'storage') storageListeners.delete(fn); },
};
Object.defineProperty(globalThis, 'window', { value: fakeWindow, configurable: true, writable: true });

/** BroadcastChannel as browsers have it: a message reaches every OTHER channel object of that name, never the sender. */
const channelsByName = new Map();
class FakeBroadcastChannel {
  constructor(name) {
    this.name = name;
    this.listeners = new Set();
    if (!channelsByName.has(name)) channelsByName.set(name, new Set());
    channelsByName.get(name).add(this);
  }
  postMessage(data) {
    const copy = structuredClone(data);
    for (const other of channelsByName.get(this.name)) {
      if (other !== this) queueMicrotask(() => other.listeners.forEach((listener) => listener({ data: copy })));
    }
  }
  addEventListener(type, listener) { if (type === 'message') this.listeners.add(listener); }
  removeEventListener(type, listener) { this.listeners.delete(listener); }
  close() { channelsByName.get(this.name)?.delete(this); }
}
globalThis.BroadcastChannel = FakeBroadcastChannel;

const tick = () => new Promise((resolve) => setTimeout(resolve, 0));
const setPath = (pathname) => { fakeWindow.location.pathname = pathname; };

/** `react-hot-toast` needs a DOM; the modules under test only call `toast.error`, so it is replaced by a recorder. */
const toastStub = {
  name: 'test-toast-stub',
  enforce: 'pre',
  resolveId: (id) => (id === 'react-hot-toast' ? '\0test-toast-stub' : null),
  load: (id) => (id === '\0test-toast-stub'
    ? 'export const toastCalls = []; const toast = { error: (m) => toastCalls.push(m), success: () => {} }; export default toast;'
    : null),
};
const serverConfig = {
  root: fileURLToPath(new URL('..', import.meta.url)),
  logLevel: 'silent',
  appType: 'custom',
  plugins: [toastStub],
  ssr: { noExternal: ['react-hot-toast'] },
  server: { middlewareMode: true, hmr: false, ws: false, open: false },
};

let server;
let tabSession;
let axiosModule;
let useAuthStore;
let dialogModule;
let axiosInstance;

// ── Requests ──────────────────────────────────────────────────────────────────
const apiCalls = [];      // requests sent through the app's axios instance: { url, auth }
const refreshCalls = [];  // calls to the refresh endpoint (global axios)
let apiStatus = 200;

const respond = (config, status) => {
  const response = { data: {}, status, statusText: '', headers: {}, config, request: {} };
  if (status >= 200 && status < 300) return response;
  throw new AxiosError('Request failed', AxiosError.ERR_BAD_REQUEST, config, {}, response);
};
const appAdapter = async (config) => {
  apiCalls.push({ url: config.url, auth: config.headers?.get?.('Authorization') ?? null });
  return respond(config, apiStatus);
};
const refreshAdapter = async (config) => {
  refreshCalls.push(axios.getUri(config));
  return respond(config, 401); // the refresh token is refused
};

before(async () => {
  server = await createServer(serverConfig);
  tabSession = await server.ssrLoadModule('/src/lib/tabSession.ts');
  axiosModule = await server.ssrLoadModule('/src/lib/axios.ts');
  axiosInstance = axiosModule.default;
  axiosInstance.defaults.adapter = appAdapter;
  axios.defaults.adapter = refreshAdapter; // the store's authService instance copies this when it is created
  ({ useAuthStore } = await server.ssrLoadModule('/src/store/auth.store.ts'));
  dialogModule = await server.ssrLoadModule('/src/components/modals/SessionEndedModal.tsx');
  axiosModule.REFRESH_HANDOFF.graceMs = 30;
  axiosModule.REFRESH_HANDOFF.pollMs = 5;
});

after(async () => { await server?.close(); });

// ── The other tab, as a bare channel object that records what it hears ───────
let otherTab;
let heard;

beforeEach(() => {
  tabSession.leaveGuestMode();
  tabSession.clearSessionNotice();
  useAuthStore.setState({ user: null, tokens: null, isAuthenticated: false, isLoading: true });
  storage.clear();
  tabStorage.clear();
  storageListeners.clear();
  setPath('/dashboard');
  fakeWindow.location.href = 'http://localhost:3000/dashboard';
  apiCalls.length = 0;
  refreshCalls.length = 0;
  apiStatus = 200;
  otherTab?.close(); // the previous test's stand-in for another tab
  const mine = [];
  heard = mine;
  otherTab = new FakeBroadcastChannel('malasakit-auth');
  otherTab.addEventListener('message', (message) => mine.push(message.data));
});

const USER = { id: 7, email: 'tab.one@example.test', role: 'OWNER', roles: ['OWNER'] };
const TOKENS = { access: 'access-token-one', refresh: 'refresh-token-one' };

/** The shared sign-in as `setAuth` leaves it in `localStorage`. */
const putSharedSignIn = (user = USER, tokens = TOKENS) => {
  storage.setItem('access_token', tokens.access);
  storage.setItem('refresh_token', tokens.refresh);
  storage.setItem('user', JSON.stringify(user));
  storage.setItem('auth-storage', JSON.stringify({ state: { user, tokens, isAuthenticated: true }, version: 0 }));
};
const sharedSnapshot = () => ['access_token', 'refresh_token', 'user', 'auth-storage'].map((key) => [key, storage.getItem(key)]);
const assertSharedSignInKept = () => {
  assert.equal(storage.getItem('access_token'), TOKENS.access);
  assert.equal(storage.getItem('refresh_token'), TOKENS.refresh);
  assert.ok(storage.getItem('user'));
  assert.ok(storage.getItem('auth-storage'));
};

// verifyAuth() and authService log every step to the console; that output breaks the test runner's message stream.
const consoleMethods = ['log', 'warn', 'error', 'debug'];
const savedConsole = {};
before(() => { for (const m of consoleMethods) { savedConsole[m] = console[m]; console[m] = () => {}; } });
after(() => { for (const m of consoleMethods) console[m] = savedConsole[m]; });

// ── Which pages are public ────────────────────────────────────────────────────
describe('isPublicPath', () => {
  const PUBLIC = [
    '/', '/user-manual', '/demo', '/login', '/register', '/register/success', '/register/set-password',
    '/forgot-password', '/forgot-password/otp', '/reset-password',
    '/features', '/pricing', '/roadmap', '/security', '/about', '/blog', '/contact',
    '/privacy-policy', '/terms-of-service', '/owasp-compliance', '/cookie-policy',
    '/book', '/book/a1b2c3', '/book/a1b2c3/success', '/portal/a1b2c3', '/portal/a1b2c3/success',
    '/client-form/a1b2c3', '/rebook/a1b2c3', '/confirm/a1b2c3', '/cancel/a1b2c3',
  ];
  const APP = [
    '/dashboard', '/diary', '/clients', '/contacts', '/reports', '/profile', '/clients/12',
    '/patients/12', '/patients/12/cases/3/clinical-documentation', '/patients/12/private-packages',
    '/clinical-notes', '/clinical-notes/5', '/appointments/4/case-resolution', '/billing/generate-invoice/3',
    '/manage', '/setup', '/setup/subscription/invoice', '/clinic-setup', '/change-password', '/unauthorized',
    '/outcome-measures/builder', '/outcome-measures/builder/NDI', '/something-nobody-routed',
  ];

  test('every page anyone can open is public', () => {
    for (const path of PUBLIC) assert.equal(tabSession.isPublicPath(path), true, path);
  });

  test('every page that needs a sign-in is an app page', () => {
    for (const path of APP) assert.equal(tabSession.isPublicPath(path), false, path);
  });

  test('case, a trailing slash, a query string or a hash do not change the answer', () => {
    for (const path of ['/User-Manual/', '/user-manual?lang=en', '/demo#top', '//demo', '/LOGIN/', '/book/ABC/?x=1']) {
      assert.equal(tabSession.isPublicPath(path), true, path);
    }
    for (const path of ['/Dashboard/', '/diary?day=1', '/clients#top']) assert.equal(tabSession.isPublicPath(path), false, path);
  });

  test('a link-token page matches its own path or a path below it, not a longer word', () => {
    for (const path of ['/booking', '/bookmarks', '/book-now', '/portals', '/confirmation', '/cancelled', '/rebooked']) {
      assert.equal(tabSession.isPublicPath(path), false, path);
    }
  });

  test('an empty path is the landing page', () => {
    assert.equal(tabSession.isPublicPath(''), true);
  });

  test('every page App.tsx wraps in PublicRoute is on the list', () => {
    // A page added to App.tsx without being added to the list would end the shared sign-in again.
    const source = readFileSync(new URL('../src/app/App.tsx', import.meta.url), 'utf8');
    const wrapped = [...source.matchAll(/<Route\s+path="([^"]+)"\s+element=\{<PublicRoute>/g)].map((m) => m[1]);
    assert.ok(wrapped.length >= 15, `expected to find the PublicRoute pages in App.tsx, found ${wrapped.length}`);
    for (const path of wrapped) assert.equal(tabSession.isPublicPath(path), true, `${path} is wrapped in PublicRoute`);
  });

  test('no page that needs a sign-in is wrapped in PublicRoute by mistake', () => {
    const source = readFileSync(new URL('../src/app/App.tsx', import.meta.url), 'utf8');
    for (const [, path] of source.matchAll(/<Route\s+path="([^"]+)"\s+element=\{<(?:ProtectedRoute|ClinicMemberRoute)>/g)) {
      assert.equal(tabSession.isPublicPath(path), false, `${path} needs a sign-in`);
    }
  });
});

// ── The persisted copy ────────────────────────────────────────────────────────
describe('tabAwareStorage', () => {
  test('a normal tab reads and writes the shared copy', () => {
    tabSession.tabAwareStorage.setItem('auth-storage', '{"a":1}');
    assert.equal(storage.getItem('auth-storage'), '{"a":1}');
    assert.equal(tabSession.tabAwareStorage.getItem('auth-storage'), '{"a":1}');
    tabSession.tabAwareStorage.removeItem('auth-storage');
    assert.equal(storage.getItem('auth-storage'), null);
  });

  test('a guest tab reads it but never writes or removes it', () => {
    storage.setItem('auth-storage', '{"a":1}');
    tabSession.enterGuestMode();
    tabSession.tabAwareStorage.setItem('auth-storage', '{"signed-out":true}');
    tabSession.tabAwareStorage.removeItem('auth-storage');
    assert.equal(tabSession.tabAwareStorage.getItem('auth-storage'), '{"a":1}');
    assert.equal(storage.getItem('auth-storage'), '{"a":1}');
  });

  test('leaving guest mode writes again', () => {
    tabSession.enterGuestMode();
    tabSession.leaveGuestMode();
    tabSession.tabAwareStorage.setItem('auth-storage', '{"b":2}');
    assert.equal(storage.getItem('auth-storage'), '{"b":2}');
  });
});

// ── Telling the other tabs ────────────────────────────────────────────────────
describe('events between tabs', () => {
  test('an announcement reaches another tab, and carries no token', async () => {
    putSharedSignIn();
    tabSession.announceSessionEvent({ type: 'session-ended', reason: 'new-tab' });
    tabSession.announceSessionEvent({ type: 'signed-in', userId: '7' });
    await tick();
    assert.equal(heard.length, 2);
    assert.equal(heard[0].type, 'session-ended');
    assert.equal(heard[0].reason, 'new-tab');
    assert.equal(heard[1].type, 'signed-in');
    assert.equal(heard[1].userId, '7');
    const everything = JSON.stringify(heard);
    for (const secret of [TOKENS.access, TOKENS.refresh]) assert.ok(!everything.includes(secret), 'a token travelled');
  });

  test('a tab hears what another tab announces, and stops when told to', async () => {
    const received = [];
    const stop = tabSession.listenForSessionEvents((event) => received.push(event));
    otherTab.postMessage({ type: 'session-ended', reason: 'new-tab', at: 1, n: 1 });
    otherTab.postMessage({ type: 'signed-in', userId: 9, at: 2, n: 2 });
    await tick();
    assert.deepEqual(received, [
      { type: 'session-ended', reason: 'new-tab' },
      { type: 'signed-in', userId: '9' },
    ]);
    stop();
    otherTab.postMessage({ type: 'session-ended', reason: 'new-tab', at: 3, n: 3 });
    await tick();
    assert.equal(received.length, 2);
  });

  test('anything that is not one of our events is ignored', async () => {
    const received = [];
    const stop = tabSession.listenForSessionEvents((event) => received.push(event));
    for (const junk of [null, 'session-ended', 42, {}, { type: 'signed-in' }, { type: 'signed-in', userId: {} },
      { type: 'session-ended', reason: 'something-else' }, { type: 'logout-everyone' }]) {
      otherTab.postMessage(junk);
    }
    await tick();
    stop();
    assert.deepEqual(received, []);
  });

  test('a tab does not hear its own announcement', async () => {
    const received = [];
    const stop = tabSession.listenForSessionEvents((event) => received.push(event));
    tabSession.announceSessionEvent({ type: 'session-ended', reason: 'new-tab' });
    await tick();
    stop();
    assert.deepEqual(received, []);
  });

  test('without BroadcastChannel, storage events carry the same events and leave nothing behind', async () => {
    const fallbackServer = await createServer(serverConfig);
    const saved = globalThis.BroadcastChannel;
    delete globalThis.BroadcastChannel;
    try {
      const fallback = await fallbackServer.ssrLoadModule('/src/lib/tabSession.ts');
      const written = [];
      const originalSet = storage.setItem.bind(storage);
      storage.setItem = (key, value) => { written.push([key, value]); originalSet(key, value); };
      fallback.announceSessionEvent({ type: 'signed-in', userId: '7' });
      storage.setItem = originalSet;
      assert.equal(written.length, 1);
      assert.equal(written[0][0], 'malasakit-auth-event');
      assert.equal(storage.getItem('malasakit-auth-event'), null, 'the event key is removed again');
      assert.deepEqual({ type: JSON.parse(written[0][1]).type, userId: JSON.parse(written[0][1]).userId }, { type: 'signed-in', userId: '7' });

      const received = [];
      const stop = fallback.listenForSessionEvents((event) => received.push(event));
      assert.equal(storageListeners.size, 1);
      const deliver = (change) => storageListeners.forEach((fn) => fn(change));
      deliver({ key: 'malasakit-auth-event', newValue: written[0][1] });
      deliver({ key: 'malasakit-auth-event', newValue: null });          // the removal that follows the write
      deliver({ key: 'malasakit-auth-event', newValue: 'not json' });
      deliver({ key: 'some-other-key', newValue: written[0][1] });
      assert.deepEqual(received, [{ type: 'signed-in', userId: '7' }]);
      stop();
      assert.equal(storageListeners.size, 0);
    } finally {
      globalThis.BroadcastChannel = saved;
      await fallbackServer.close();
    }
  });
});

// ── What a tab does with an event ─────────────────────────────────────────────
describe('noticeFor', () => {
  const signedInAs = (userId) => ({ signedIn: true, userId });
  const ended = { type: 'session-ended', reason: 'new-tab' };

  test('a signed-in tab is told its session ended when another tab opened an app page', () => {
    assert.equal(tabSession.noticeFor(ended, signedInAs('7')), 'new-tab');
  });

  test('a signed-in tab is told when a different person signs in', () => {
    assert.equal(tabSession.noticeFor({ type: 'signed-in', userId: '8' }, signedInAs('7')), 'other-user');
  });

  test('the same person signing in again does not interrupt the tab', () => {
    assert.equal(tabSession.noticeFor({ type: 'signed-in', userId: '7' }, signedInAs('7')), null);
  });

  test('a tab that does not know who it is treats another sign-in as a different person', () => {
    assert.equal(tabSession.noticeFor({ type: 'signed-in', userId: '7' }, signedInAs(null)), 'other-user');
  });

  test('a tab that is not signed in is never interrupted', () => {
    const out = { signedIn: false, userId: null };
    assert.equal(tabSession.noticeFor(ended, out), null);
    assert.equal(tabSession.noticeFor({ type: 'signed-in', userId: '8' }, out), null);
  });

  test('a guest tab is never interrupted', () => {
    tabSession.enterGuestMode();
    assert.equal(tabSession.noticeFor(ended, signedInAs('7')), null);
    assert.equal(tabSession.noticeFor({ type: 'signed-in', userId: '8' }, signedInAs('7')), null);
  });
});

describe('the notice', () => {
  test('it is shown once, keeps its first reason, tells subscribers and can be cleared', () => {
    const changes = [];
    const unsubscribe = tabSession.subscribeSessionNotice(() => changes.push(tabSession.getSessionNotice()));
    assert.equal(tabSession.getSessionNotice(), null);
    tabSession.showSessionNotice('new-tab');
    tabSession.showSessionNotice('other-user');
    assert.deepEqual(tabSession.getSessionNotice(), { reason: 'new-tab' });
    tabSession.clearSessionNotice();
    tabSession.clearSessionNotice();
    assert.equal(tabSession.getSessionNotice(), null);
    assert.deepEqual(changes, [{ reason: 'new-tab' }, null]);
    unsubscribe();
    tabSession.showSessionNotice('other-user');
    assert.equal(changes.length, 2);
  });

  test('a tab may use the shared sign-in unless it is a guest tab or is showing the notice', () => {
    assert.equal(tabSession.canUseSharedSession(), true);
    tabSession.showSessionNotice('new-tab');
    assert.equal(tabSession.canUseSharedSession(), false);
    tabSession.clearSessionNotice();
    assert.equal(tabSession.canUseSharedSession(), true);
    tabSession.enterGuestMode();
    assert.equal(tabSession.canUseSharedSession(), false);
    tabSession.leaveGuestMode();
    assert.equal(tabSession.canUseSharedSession(), true);
  });
});

// ── Opening a tab (the client's steps) ────────────────────────────────────────
describe('a tab with no marker (verifyAuth)', () => {
  test('on the user manual, the shared sign-in is left exactly as it was', async () => {
    putSharedSignIn();
    useAuthStore.setState({ user: USER, tokens: TOKENS, isAuthenticated: true }); // what the store loads from storage
    const before = sharedSnapshot();
    setPath('/user-manual');

    assert.equal(await useAuthStore.getState().verifyAuth(), false);

    assert.deepEqual(sharedSnapshot(), before, 'the shared tokens and the persisted copy must not change');
    assert.equal(useAuthStore.getState().isAuthenticated, false, 'this tab itself runs signed out');
    assert.equal(useAuthStore.getState().user, null);
    assert.equal(useAuthStore.getState().isLoading, false);
    assert.equal(tabSession.isGuestTab(), true);
    await tick();
    assert.deepEqual(heard, [], 'a public page tells nobody anything');
  });

  test('every public page behaves like the manual', async () => {
    for (const path of ['/', '/demo', '/login', '/features', '/book/a1b2c3', '/portal/a1b2c3', '/client-form/a1b2c3',
      '/confirm/a1b2c3', '/cancel/a1b2c3', '/rebook/a1b2c3', '/reset-password', '/register/set-password', '/forgot-password']) {
      tabSession.leaveGuestMode();
      putSharedSignIn();
      const before = sharedSnapshot();
      setPath(path);
      await useAuthStore.getState().verifyAuth();
      assert.deepEqual(sharedSnapshot(), before, path);
      assert.equal(tabSession.isGuestTab(), true, path);
    }
    await tick();
    assert.deepEqual(heard, []);
  });

  test('on an app page, the shared sign-in ends and the other tabs are told', async () => {
    putSharedSignIn();
    setPath('/dashboard');

    assert.equal(await useAuthStore.getState().verifyAuth(), false);

    for (const key of ['access_token', 'refresh_token', 'user']) assert.equal(storage.getItem(key), null, key);
    const persisted = JSON.parse(storage.getItem('auth-storage') ?? 'null');
    assert.ok(!persisted?.state?.isAuthenticated && !persisted?.state?.tokens, 'the persisted copy holds no sign-in');
    assert.equal(useAuthStore.getState().isAuthenticated, false);
    assert.equal(tabSession.isGuestTab(), false, 'this tab is not a guest: it ended the session');
    await tick();
    assert.deepEqual(heard.map(({ type, reason }) => ({ type, reason })), [{ type: 'session-ended', reason: 'new-tab' }]);
  });

  test('React running the check twice announces once', async () => {
    putSharedSignIn();
    await useAuthStore.getState().verifyAuth();
    await useAuthStore.getState().verifyAuth();
    await tick();
    assert.equal(heard.length, 1);
  });

  test('on an app page with no sign-in to end, nobody is told', async () => {
    await useAuthStore.getState().verifyAuth();
    await tick();
    assert.deepEqual(heard, []);
  });

  test('with the marker, the tab is not a guest, on any page', async () => {
    tabStorage.setItem('session_active', '1');
    setPath('/user-manual');
    assert.equal(await useAuthStore.getState().verifyAuth(), false); // no tokens stored: nothing to restore
    assert.equal(tabSession.isGuestTab(), false);
    await tick();
    assert.deepEqual(heard, []);
  });
});

// ── Signing in and out ────────────────────────────────────────────────────────
describe('setAuth, logout and leaveSharedSession', () => {
  test('signing in from a guest tab joins the shared sign-in and tells the other tabs', async () => {
    setPath('/login');
    await useAuthStore.getState().verifyAuth();
    assert.equal(tabSession.isGuestTab(), true);

    useAuthStore.getState().setAuth(USER, TOKENS);

    assert.equal(tabSession.isGuestTab(), false);
    assertSharedSignInKept();
    assert.equal(tabStorage.getItem('session_active'), '1');
    assert.equal(JSON.parse(storage.getItem('auth-storage')).state.isAuthenticated, true, 'the persisted copy is written again');
    await tick();
    assert.deepEqual(heard.map(({ type, userId }) => ({ type, userId })), [{ type: 'signed-in', userId: '7' }]);
  });

  test('saving the same person again says nothing, a different person says so', async () => {
    useAuthStore.getState().setAuth(USER, TOKENS);
    await tick();
    heard.length = 0;
    useAuthStore.getState().setAuth({ ...USER, clinic_setup_complete: true }, TOKENS);
    await tick();
    assert.deepEqual(heard, []);
    useAuthStore.getState().setAuth({ ...USER, id: 8 }, { access: 'access-token-two', refresh: 'refresh-token-two' });
    await tick();
    assert.deepEqual(heard.map(({ type, userId }) => ({ type, userId })), [{ type: 'signed-in', userId: '8' }]);
  });

  test('a normal sign-out still clears the shared sign-in', async () => {
    useAuthStore.getState().setAuth(USER, TOKENS);
    useAuthStore.getState().logout();
    for (const key of ['access_token', 'refresh_token', 'user', 'last_activity']) assert.equal(storage.getItem(key), null, key);
    assert.equal(tabStorage.getItem('session_active'), null);
    assert.equal(useAuthStore.getState().isAuthenticated, false);
  });

  test('a guest tab that calls logout does not end the sign-in it does not belong to', async () => {
    putSharedSignIn();
    setPath('/user-manual');
    await useAuthStore.getState().verifyAuth();
    const before = sharedSnapshot();
    useAuthStore.getState().logout();
    assert.deepEqual(sharedSnapshot(), before);
    assert.equal(useAuthStore.getState().isAuthenticated, false);
  });

  test('"Okay, sign out" leaves this tab and does not touch the tokens, which may now belong to someone else', () => {
    useAuthStore.getState().setAuth(USER, TOKENS);
    // Another tab has signed in as someone else since: its tokens are what storage holds now.
    const theirs = { access: 'access-token-two', refresh: 'refresh-token-two' };
    const other = { ...USER, id: 8 };
    putSharedSignIn(other, theirs);
    storage.setItem('diary_practitioner_7_1', '12');
    storage.setItem('diary_practitioner_8_1', '15');
    const before = sharedSnapshot();

    useAuthStore.getState().leaveSharedSession();

    assert.deepEqual(sharedSnapshot(), before, "the other person's sign-in must survive");
    assert.equal(tabStorage.getItem('session_active'), null);
    assert.equal(useAuthStore.getState().isAuthenticated, false);
    assert.equal(useAuthStore.getState().user, null);
    assert.equal(tabSession.isGuestTab(), true);
    assert.equal(storage.getItem('diary_practitioner_7_1'), null, "this person's remembered Diary filter is cleared");
    assert.equal(storage.getItem('diary_practitioner_8_1'), '15', "the other person's is not");
  });
});

// ── Requests ──────────────────────────────────────────────────────────────────
describe('requests from a tab that does not own the sign-in', () => {
  test('a normal tab sends the stored token (control)', async () => {
    putSharedSignIn();
    await axiosInstance.get('/patients/');
    assert.deepEqual(apiCalls.map((c) => c.auth), [`Bearer ${TOKENS.access}`]);
  });

  test('a guest tab sends no token, although one is stored', async () => {
    putSharedSignIn();
    setPath('/user-manual');
    await useAuthStore.getState().verifyAuth();
    await axiosInstance.get('/public-thing/');
    assert.deepEqual(apiCalls.map((c) => c.auth), [null]);
  });

  test('a guest tab that is refused does not refresh, sign out or touch the sign-in', async () => {
    putSharedSignIn();
    setPath('/user-manual');
    await useAuthStore.getState().verifyAuth();
    const before = sharedSnapshot();
    apiStatus = 401;

    await assert.rejects(axiosInstance.get('/patients/'), (error) => error.response?.status === 401);

    assert.equal(refreshCalls.length, 0, 'no refresh');
    assert.deepEqual(sharedSnapshot(), before);
    assert.equal(fakeWindow.location.href, 'http://localhost:3000/dashboard', 'no redirect to /login');
    assert.equal(apiCalls.length, 1, 'no retry');
  });

  test('a normal tab that is refused still tries a refresh (control)', async () => {
    putSharedSignIn();
    apiStatus = 401;
    await assert.rejects(axiosInstance.get('/patients/'));
    assert.equal(refreshCalls.length, 1);
  });

  test('a tab showing the "session ended" dialog sends nothing under the stored sign-in', async () => {
    putSharedSignIn({ ...USER, id: 8 }, { access: 'access-token-two', refresh: 'refresh-token-two' });
    tabSession.showSessionNotice('other-user');
    await axiosInstance.get('/patients/');
    assert.deepEqual(apiCalls.map((c) => c.auth), [null]);

    const before = sharedSnapshot();
    apiStatus = 401;
    await assert.rejects(axiosInstance.get('/patients/'));
    assert.equal(refreshCalls.length, 0);
    assert.deepEqual(sharedSnapshot(), before);
  });
});

// ── The dialog ────────────────────────────────────────────────────────────────
describe('SessionEndedDialog', () => {
  const render = (reason) => renderToStaticMarkup(createElement(dialogModule.SessionEndedDialog, { reason, onConfirm: () => {} }));

  test('it has a title, the reason, the unsaved-work warning and exactly one button', () => {
    const html = render('new-tab');
    assert.ok(html.includes('Your session has ended'));
    assert.ok(html.includes('opened in another tab or window'));
    assert.ok(html.includes('Changes you had not saved on this page will be lost.'));
    assert.equal((html.match(/<button/g) ?? []).length, 1, 'the only way forward is the one button');
    assert.ok(html.includes('>Okay, sign out</button>'));
  });

  test('it is a modal alert dialog with a label and a description', () => {
    const html = render('new-tab');
    assert.ok(html.includes('role="alertdialog"'));
    assert.ok(html.includes('aria-modal="true"'));
    assert.ok(html.includes('aria-labelledby="session-ended-title"'));
    assert.ok(html.includes('aria-describedby="session-ended-message"'));
    assert.ok(html.includes('id="session-ended-title"') && html.includes('id="session-ended-message"'));
  });

  test('another person signing in reads differently from another tab opening', () => {
    const other = render('other-user');
    assert.ok(other.includes('Another person signed in to Malasakit on this browser'));
    assert.ok(!other.includes('opened in another tab or window'));
    assert.notEqual(other, render('new-tab'));
  });

  test('it offers no way to dismiss it', () => {
    const html = render('new-tab');
    assert.ok(!/aria-label="Close"/i.test(html));
    assert.ok(!/>(Cancel|Close|Dismiss|Stay signed in)</i.test(html));
  });
});
