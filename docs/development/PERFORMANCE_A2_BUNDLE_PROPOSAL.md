# Performance Quick Win A2: JavaScript bundle (proposal)

**Status:**
- **A2-1 and A2-2: Implemented locally (2026-12-07), not committed or deployed.** Results are in §12; the final regression verification is in §13.
- A2-3 to A2-7: Proposed, not started.
- The investigation in §1 to §11 was read-only and is kept as written. Where the implementation differs from the proposal, §12.2 says so.
**Finding:** F-04 in the [performance audit](PERFORMANCE_AUDIT.md) (one 5.55 MB JavaScript file for every page). Roadmap: step A (quick wins) and R-18.
**Scope:** the frontend JavaScript bundle. Fonts (F-05), images (F-37) and caching headers are mentioned only where they affect the measurements.

**Evidence labels:**
- **Measured:** a build, a Lighthouse run or an HTTP request.
- **Prototype:** measured on a throwaway copy of the frontend in the session scratchpad, never in the repository.
- **Estimated:** derived from measurements.
- **Code:** read in the source.

---

## 1. Summary

- **One file holds the whole app.** Every visitor, including the public landing page, downloads one 5.55 MB JavaScript file (1.52 MB over the wire with Vercel's brotli) before anything renders. It contains every screen and every heavy library: PDF export, the rich-text editor, charts, the drawing canvas, maps and the phone-number input. (Measured)
- **`App.tsx` imports all 54 pages statically.** Nothing is split by route. (Code)
- **Main change:** load each route's page only when it is visited, using `React.lazy` and `Suspense`, and keep the landing page in the main file.
  - In a prototype, the JavaScript a landing visitor needs before the first render fell from **5,551,842 to 631,481 bytes (−88.6%)**. Brotli at maximum quality: **1,122,035 → 175,316 (−84.4%)**. (Prototype)
  - Total JavaScript across all chunks stays about the same, 6.21 to 6.23 MB raw. Splitting doesn't delete code; each page downloads only what it needs.
- **Lighthouse on `/`, current build against prototype (local, brotli):**
  - **Desktop:** LCP 2.2 → 1.3 s; FCP 1.5 → 0.8 s; JavaScript transferred 1.12 MB → 177 KB.
  - **Mobile:** with Google Fonts blocked to isolate JavaScript, LCP 8.1 → 2.7 s, TBT 300 → 120–130 ms, time to interactive 7.8 → 2.6 s. With Google Fonts loading, mobile results are noisy and the render-blocking Google Fonts stylesheet (F-05) becomes the main delay. (Prototype)
- These are local measurements. Production gains must be measured after deployment (§9).

---

## 2. Sizes: what each number means

These are different measures; this document never uses one in place of another.

| Term | Meaning |
|---|---|
| **Raw** | Bytes of the minified file on disk. |
| **Transferred** | Bytes over the network after HTTP compression. For production this is measured from Vercel. Locally it is brotli quality 11 or gzip level 9 from Node's `zlib`, which compresses better than Vercel's brotli. |
| **Initial load** | JavaScript the browser must download before the first React render: the entry file and its static imports, as listed in `index.html`. |
| **Total bundle** | All JavaScript chunks, including the ones a visitor may never load. |
| **Pre-minify** | Rollup's per-module size before minification. Used only for proportions. |

---

## 3. Measured baseline (2026-12-07)

### 3.1 Configuration (Code)
- `frontend/vite.config.ts`:
  - plugins `@vitejs/plugin-react` and `@tailwindcss/vite`;
  - the `@` alias;
  - development-server proxy settings;
  - **no `build` section:** no `rollupOptions`, `manualChunks`, `cssCodeSplit` or `chunkSizeWarningLimit` changes.
  - Vite 7 defaults apply: build target "Baseline widely available", CSS code splitting on, module preload on.
- `frontend/src/main.tsx`: imports `App`, `index.css`, six `@fontsource` weights and the query client.
- `frontend/index.html`:
  - loads one module script and one stylesheet;
  - links Google Fonts (render-blocking, F-05);
  - shows a static loading overlay that is removed on `window.load`.
- **`frontend/src/app/App.tsx`:**
  - **54 page components are imported statically**, and none uses `lazy`;
  - all routes sit in one `<Routes>`;
  - `App` shows its own `LoadingScreen` until `verifyAuth()` resolves.
  - For a visitor with no session, `verifyAuth()` returns with no network call (`store/auth.store.ts:166-186`).
- **Existing code splitting:** only the User Manual's 35 chapters (`landing/data/manual-registry.ts`, `lazy(() => import(...))`), plus two chunks that jsPDF loads itself (canvg and DOMPurify).

### 3.2 Local production build (Measured)
**How it was built:**
- `npx vite build` with the project's own `vite.config.ts`, loaded through a wrapper config in the session scratchpad. The wrapper only adds a plugin that records chunk and module metadata, and writes the output to the scratchpad.
- Sources: the working tree at `5a3b4ec` plus the uncommitted A1 hero change, which doesn't affect JavaScript size.
- `npm run build` on the same tree reports the main chunk as "5,551.73 kB │ gzip: 1,489.12 kB".

| Item | Raw | gzip (level 9) | brotli (quality 11) |
|---|---|---|---|
| All JS, 39 chunks | 6,206,312 | 1,656,594 | 1,268,133 |
| **Entry `index-*.js` (the initial load)** | **5,551,799** (89.5% of JS) | **1,483,429** | **1,122,641** |
| 35 User Manual chapters (lazy) | 471,756 total | — | — |
| `canvg` (loaded by jsPDF on demand) | 158,791 | 52,858 | 46,185 |
| `dompurify` (loaded by jsPDF on demand) | 22,582 | 8,669 | 7,818 |
| `DocCallout` (shared by chapters) | 1,384 | — | — |
| Entry CSS `index-*.css` | 270,131 | 44,617 | 35,526 |

- The entry file has **no static imports**, so its initial load is exactly that one file.
- It holds 1,952 modules.

### 3.3 Production, live site (Measured, read-only GET, 2026-12-07)
URL: `https://www.malasakitsystems.com/` (`malasakitsystems.com` answers with a 308 redirect to it).

| Request | Bytes on the wire | Headers |
|---|---|---|
| Entry `index-NEPJvEq7.js`, `Accept-Encoding: br` | **1,521,530** | `content-encoding: br`, `x-vercel-cache: HIT`, `cache-control: public, max-age=0, must-revalidate` |
| Same, `Accept-Encoding: gzip` | 1,501,261 | `content-encoding: gzip` |
| Same, no compression | 5,551,811 | — |
| Entry CSS, `br` | 43,727 | — |

- Vercel's brotli is weaker than local quality 11: 1.52 MB against an estimated 1.12 MB. So **local brotli figures understate real transfer by about 35%**, and every "transferred" figure in this document says which source it uses.
- `max-age=0, must-revalidate` means returning visitors revalidate the file (a small 304 response) instead of re-downloading it. Long-lived `immutable` caching of hashed `/assets/*` is a separate change in `vercel.json`, outside A2.

### 3.4 Local Lighthouse baseline, current build (Measured)
**Setup:**
- Lighthouse 12.8.2 from the existing npx cache (nothing installed), headless Brave 158.
- A scratch Node server that sends brotli quality 11 and supports HTTP ranges, so the landing video loads only its metadata, as on Vercel.
- Page `/`, three runs each.

| Mode | Score | FCP | LCP | TBT | Speed Index | JS transferred | Total bytes | JS start-up | Unused JS |
|---|---|---|---|---|---|---|---|---|---|
| Desktop preset | 79–82 | 1.5 s | 2.2 s | 0 ms | 1.5–2.6 s | 1,124,049 | 2,131,872 | 75–76 ms | 908 KB |
| Mobile, applied throttling | 47–49 | 4.7–8.2 s | 9.2–14.4 s | 300–440 ms | 7.4–12.2 s | 1,124,049 | 3,046,250 | 502–530 ms | 908 KB |
| Mobile, applied throttling, Google Fonts blocked | 63 | 1.6 s | 8.1 s | 300–310 ms | 5.9 s | 1,124,049 | 2,833,988 | 507–529 ms | 908 KB |

- Lighthouse reports **about 81% of the landing page's JavaScript as unused** at load: 908 KB of 1,124 KB transferred.
- **Mobile noise:** the render-blocking Google Fonts stylesheet (212 KB from a third-party server, F-05) took 2.8 to 7.9 s under mobile throttling. That makes FCP and LCP swing between runs. Blocking it on both builds gives steady numbers that isolate the JavaScript effect. That is a controlled condition, not what visitors see.
- On mobile, **FCP is the static loading overlay in `index.html`, not the React page.** In one run FCP was 4.7 s while the entry script was still downloading (it finished at 8.5 s).

---

## 4. What the entry file contains

### 4.1 By library family (Measured: minified bytes per source, from the entry file's source map)

| Library family | Minified bytes | Share | Used by (Code) |
|---|---|---|---|
| PDF export: `jspdf`, `html2canvas`, `html2canvas-pro`, `pako`, `fflate` and others | 827,941 | 14.9% | Print and email of notes and consent forms, outcome PDFs, the portal's branch map |
| Rich text: `@tiptap/*`, `prosemirror-*`, `linkifyjs`, `tiptap-pagination-plus` | 457,078 | 8.2% | Letter templates (Manage), clinical letters and document preview |
| React, `react-dom`, `scheduler` | 392,712 | 7.1% | Everywhere (stays in the entry) |
| Charts: `recharts`, `d3-*`, `@reduxjs/toolkit`, `immer`, `decimal.js-light`, `es-toolkit` | 380,275 | 6.8% | Dashboard charts, outcome trend chart and print |
| Canvas: `konva`, `react-konva`, `react-reconciler` | 316,264 | 5.7% | `ChartDrawingCanvas` (body chart) only |
| UI libraries: Headless UI, Floating UI, `lucide-react`, toast, `qrcode.react`, reCAPTCHA | 201,227 | 3.6% | Various |
| Phone input: `react-phone-number-input`, `libphonenumber-js` | 200,709 | 3.6% | 13 files: registration, patient and contact forms, public client form |
| Maps: `leaflet`, `react-leaflet` | 162,087 | 2.9% | Clinic profile, location picker, portal branch map |
| Animation: `motion` and `framer-motion` | 151,056 | 2.7% | Only `landing/components/motion/RotatingText.tsx` (the landing hero) |
| Router, TanStack Query, forms, `zod`, `axios`, `zustand`, `date-fns` | 136,503 | 2.5% | Everywhere |
| Other npm | 27,968 | 0.5% | — |

- The source map accounts for 5,547,066 of the 5,551,842 bytes; 2,524 bytes are unmapped.
- About 58% of the entry is npm code and about 41% is app code.
- The six families the landing page never uses (PDF, rich text, charts, canvas, phone input and maps) add up to about **2.34 MB minified**.

### 4.2 By app area (Measured, minified)

| Area | Bytes | Area | Bytes |
|---|---|---|---|
| `features/appointments` | 370,705 | `features/outcomes` | 95,058 |
| `features/setup` | 328,416 | `features/clinical-template` | 85,383 |
| `features/patients` | 233,408 | `features/auth` | 76,616 |
| `features/reports` | 209,867 | `features/patient-portal` | 71,666 |
| `features/manage` | 194,072 | `features/billing` | 63,156 |
| `features/landing` | 174,901 | `features/contacts` | 49,818 |
| `features/clinical-documentation` | 109,984 | everything else | about 250,000 |

A landing visitor needs only `features/landing`, `app`, the stores, the services and the route guards. Every other area is downloaded for nothing.

### 4.3 Dependency findings (Code and Measured)
- **Static imports defeat the dynamic ones.**
  - `SendConsentFormModal` and `SendClinicalNoteModal` already load `jspdf` and `html2canvas-pro` with `await import(...)`.
  - `outcomes/utils/pdf.ts`, `clinical-documentation/components/PrintNoteModal.tsx` and `SendNoteEmailModal.tsx` import them statically.
  - The static imports put both libraries in the main bundle anyway.
- **Two versions of the same tool.**
  - `html2canvas` (202,555 bytes minified) is imported only by `patient-portal/components/BranchLocationModal.tsx`.
  - Four other files use the maintained fork `html2canvas-pro` (231,625 bytes).
- **Dependencies with no imports.**
  - `react-pdf`, `html-to-image` and `@heroicons/react` are in `package.json` but not imported anywhere in `src`, `index.html` or `vite.config.ts`.
  - They are **not in the bundle** (tree-shaking removes them), so removing them saves install time, not download size.
- **Nested duplicate copies.**
  - `immer` (inside `@reduxjs/toolkit`), `react-is` (inside `hoist-non-react-statics`) and `@floating-ui/react` (inside `@headlessui/react`) are each bundled twice.
  - Together they add about 18 KB minified. Not worth acting on.
- **Animation on the landing page.** `motion`/`framer-motion` (151 KB minified) is used only by the hero's rotating word. After route splitting it is the largest library left in the landing page's initial load, after React.

---

## 5. Prototype measurement (Prototype)

**Method:**
- `frontend/` was copied to the session scratchpad without `node_modules`, `dist` or `.env` files.
- A script rewrote only the copy's `App.tsx`:
  - the 54 page imports became `lazy(() => import(...))`;
  - `LandingPage` and the always-mounted components (`FloatingNotificationsContainer`, `FeatureAccessGuard`, `SubscriptionEndedModal`, `LogoutConfirmModal`) stayed static;
  - `<Routes>` was wrapped in `<Suspense fallback={<LoadingScreen />}>`.
- `npx tsc -b` → exit 0; `npx vite build` → exit 0.
- The repository was not changed.

| Measure | Current | Prototype | Change |
|---|---|---|---|
| JS chunks | 39 | 212 | — |
| Total JS, raw | 6,208,132 | 6,226,858 | +0.3% |
| Total JS, brotli quality 11 | 1,268,718 | 1,470,251 | +15.9% (many small files compress less well) |
| **Initial load for `/`, raw** | **5,551,842** | **631,481** | **−88.6%** |
| **Initial load for `/`, gzip level 9** | **1,483,463** | **203,730** | **−86.3%** |
| **Initial load for `/`, brotli quality 11** | **1,122,035** | **175,316** | **−84.4%** |
| Initial load for `/`, Vercel brotli | 1,521,530 (measured, production) | about 175–240 KB (Estimated) | — |

- The Vercel figure for the prototype is estimated: the low end is the local brotli size; the high end scales it by production's 1.36× brotli ratio.
- The current build's sizes here differ by 43 bytes from §3.2 because the source-map build adds a `sourceMappingURL` comment.

**First view of other pages in the prototype** (entry plus the route's chunks, brotli quality 11):

| Page | Extra chunks | First-view total | Current |
|---|---|---|---|
| `/login` | 5 | 179,341 | 1,122,035 |
| `/user-manual` | 3 (plus the chapter on demand) | 181,098 | 1,122,035 |
| `/register` | 7 | 222,360 | 1,122,035 |
| `/dashboard` | 18 | 300,601 | 1,122,035 |
| `/book/:token` (patient portal) | 27 | 323,453 | 1,122,035 |
| `/diary` | 64 | 430,854 | 1,122,035 |
| Clinical documentation workspace | 50 | 757,450 | 1,122,035 |

**What is still in the prototype's landing entry** (pre-minify share):
- `react-dom` 34%;
- `motion-dom` and `framer-motion` 29%;
- `features/landing` 8%;
- `axios` 6%;
- `react-router` 5%;
- TanStack Query 5%.

No PDF, rich-text, chart, canvas, map or phone-input code remains.

**CSS:** the prototype splits CSS into three files:
- the main CSS, 251,292 bytes;
- `leaflet-*.css`, 15,607 bytes;
- `style-*.css`, 3,234 bytes (the phone input's stylesheet).

The current build has one CSS file.

**Lighthouse, prototype** (same setup as §3.4, three runs each):

| Mode | Score | FCP | LCP | TBT | Speed Index | Time to interactive | JS transferred | Total bytes | Unused JS |
|---|---|---|---|---|---|---|---|---|---|
| Desktop preset | 87–96 | 0.8 s | 1.3 s | 0 ms | 1.0–4.5 s | — | 177,317 | 1,179,119 | 78 KB |
| Mobile, applied throttling | 55–75 | 3.5–8.6 s | 3.8–8.8 s | 110 ms | 7.1–12.2 s | — | 177,317 | 2,093,497–2,094,997 | 77 KB |
| Mobile, Google Fonts blocked | 94 | 1.5 s | 2.7 s | 120–130 ms | 3.4 s | 2.6 s (current: 7.8 s) | 177,317 | 1,881,235 | 77 KB |

- With fonts blocked, the entry script finishes downloading at 2.35 s instead of 7.4 s.
- The mobile range with Google Fonts loading comes from that third-party stylesheet (2.8 to 7.9 s in these runs). That's why F-05 should ship with or right after A2.
- These are local figures for a prototype, not production results. §9 sets out the real before-and-after measurements.

---

## 6. Proposed changes, ranked

Ranked by impact on landing-page and first-visit loading, then by risk.

| # | Change | Impact | Risk | Effort |
|---|---|---|---|---|
| **A2-1** | Route-level lazy loading in `App.tsx`: `lazy()` for every page except `LandingPage`; `Suspense` around `<Routes>`. Keep route guards, global modals and stores static. | **Very high:** −84 to −89% initial JS on `/` (Prototype). Every page's first view gets smaller. | Low to medium (§7) | Small: one file, about 60 lines |
| **A2-2** | Recover from failed chunk loads: a `vite:preloadError` listener in `main.tsx` that reloads the page once, plus a simple error boundary around `Suspense`. *Superseded (2026-12-07): implemented as a `lazy()` wrapper that catches the failed `import()` itself, with no `main.tsx` change. See §12.2.* | Prevents errors rather than speeding anything up. **Required with A2-1.** | Low | Small |
| **A2-3** | Make the remaining static PDF imports dynamic (`outcomes/utils/pdf.ts`, `PrintNoteModal.tsx`, `SendNoteEmailModal.tsx`), as the other two modals already do. | Medium for signed-in users: about 0.8 MB minified leaves the clinical documentation and outcomes chunks until someone prints or emails. No effect on `/` once A2-1 is in. | Low to medium: print and email flows need retesting | Small |
| **A2-4** | Switch `BranchLocationModal` from `html2canvas` to `html2canvas-pro`, like the other four files, then remove `html2canvas` from `package.json` (needs approval). | Low to medium: about 203 KB minified less in total, in the patient-portal chunk only. | Medium: the map screenshot must look the same | Small |
| **A2-5** | Load the landing page's AI chat widget (and its reCAPTCHA) only when it is opened. Later, consider sections below the fold. | Low: a few KB of JS, plus the reCAPTCHA script request. | Low | Small |
| **A2-6** | The hero's rotating word: about 151 KB minified of `motion` for one effect. Options: lazy-load the motion component and render the first word statically, or keep it. | Medium for `/`: the largest library left after A2-1, about 29% of the prototype entry pre-minify. | **Visual, needs owner approval** | Medium |
| **A2-7** | Remove dependencies with no imports: `react-pdf`, `html-to-image`, `@heroicons/react`. | None for bundle size (already tree-shaken); install size and upkeep only. | Low: dependency change, needs approval | Small |
| — | `manualChunks` vendor split | Not recommended now. It doesn't reduce initial bytes; it only helps caching between releases, and assets are served with `max-age=0` anyway. Reconsider together with `immutable` caching headers. | — | — |
| — | Nested duplicates (`immer`, `react-is`, `@floating-ui/react`) | About 18 KB minified. No action. | — | — |

**Recommended first chunk:** A2-1 and A2-2 together, then measure. A2-3 next. A2-4 to A2-7 only after separate approval.

**Related, outside A2:** F-05, removing the render-blocking Google Fonts stylesheet. In the prototype runs it was the main remaining mobile delay.

### 6.1 A2-1 design details (Proposed)
- **Named exports** use `lazy(() => import('@/features/...').then(m => ({ default: m.Name })))`. Default exports use `lazy(() => import(...))`. This is the pattern the prototype type-checked.
- **`LandingPage` stays static,** so `/` doesn't wait for a second request.
- **Route guards** (`ProtectedRoute`, `PublicRoute`, `ClinicMemberRoute`, `ClinicSetupRoute`, `ChangePasswordRoute`, `ResetPasswordRoute`, `OnboardingPasswordRoute`) stay static and unchanged, so redirects happen before any page chunk is requested.
- **Always-mounted parts stay static:** `Toaster`, `FloatingNotificationsGuard`, `GlobalLogoutModal`, `SubscriptionEndedModal`, `SessionGuard` and `Analytics`.
- **`Suspense` fallback:** a small, neutral loader. The full-screen `LoadingScreen` would flash between in-app pages. Optionally, preload the dashboard chunk after a successful sign-in.
- **CSS ordering:** keep Vite's CSS code splitting (default) and check pages that use Leaflet and the phone input visually. If ordering problems appear, setting `build.cssCodeSplit: false` keeps one CSS file, as today, at the cost of about 6 KB brotli on `/`. That is a configuration change and needs separate approval.

---

## 7. Risks and how they are handled

| Risk | Where | Handling |
|---|---|---|
| **Failed chunk load after a deploy:** a tab opened before a release requests an old chunk that no longer exists. Vercel's `/(.*)` → `/index.html` rewrite returns HTML, so the import fails with a MIME error. | Every lazy route | A2-2: a `vite:preloadError` handler reloads the page once (with a guard against reload loops); an error boundary shows "Reload" instead of a blank screen. Test by building twice and keeping an old tab open. |
| **Loading flashes** between pages while a chunk downloads | In-app navigation | A small `Suspense` fallback; optional preloading of likely next pages (dashboard after sign-in). Measure with throttling. |
| **Authentication and redirects** | `PublicRoute` and `ProtectedRoute` | Guards stay static and wrap the lazy element, so they run first. `verifyAuth()` and the `isInitializing` screen are unchanged. Test deep links and refreshes on protected pages while signed out (→ `/login`), signed in on `/` (→ `/dashboard`), with `must_change_password` and with incomplete clinic setup. |
| **Public token pages** (`/book/:token`, `/confirm/:token`, `/cancel/:token`, `/rebook/:token`, `/client-form/:token`) | Patients' email and SMS links | Not inside `PublicRoute`, and unchanged apart from loading lazily. Test each page with a valid token on the scratch backend. |
| **CSS cascade order** | Leaflet maps, phone-number input | Visual check. If needed, `cssCodeSplit: false` (separate approval). |
| **Print and PDF timing** (A2-3) | `PrintNoteModal` opens a window after asynchronous work | It already awaits `html2canvas` before `window.open`; the dynamic import adds one more await on first use. Test in Chrome and Safari for popup blocking. |
| **The `index.html` loading overlay and `window.load`** | `/` | Not changed. The overlay hides on `load`. With a smaller entry, `load` comes earlier. Measure, don't assume. |
| **WebSocket and notification components** | Always mounted | Not moved into lazy chunks. |
| **Caching** | All assets | `max-age=0, must-revalidate` today. More files mean more revalidation requests on repeat visits; HTTP/2 makes these cheap. Changing it to `immutable` is out of scope. |

---

## 8. What is not proposed
- No change to the authentication flow, `verifyAuth`, route guards, stores, API calls or backend.
- No new dependencies and no build plugins.
- No `vercel.json`, `index.html` or loading-screen changes. Separate items: F-05 fonts, F-34 loading screen, cache headers.
- No visual changes. A2-6 is listed but needs separate approval.

---

## 9. Verification plan and before-and-after metrics

**Build (each change):**
- `npm run build` → exit 0; record the "Some chunks are larger than 500 kB" warning (expected to disappear for the entry).
- `npx tsc -b` (part of the build).
- `npm run lint`: no new problems in the changed files. The repository total fails today, 515 problems on 2026-12-07.
- `npm test` (`tests/session-refresh.test.mjs`).

**Bundle metrics,** with the same scratch method and scripts as §3.2 and §5:

| Metric | Baseline (Measured) | Target for A2-1 + A2-2 |
|---|---|---|
| Initial JS for `/`, raw | 5,551,799 | under 700 KB |
| Initial JS for `/`, brotli quality 11 | 1,122,641 | under 200 KB |
| Initial JS for `/login`, brotli quality 11 | 1,122,641 | under 200 KB |
| Total JS, raw | 6,206,312 | about the same (±5%) |
| Largest chunk, raw | 5,551,799 | under 500 KB, or explained |
| Unused JS on `/` (Lighthouse) | 908 KB | under 100 KB |

**Lighthouse, local** (same server and settings, three runs each, report the median):
- Desktop: FCP, LCP, TBT, Speed Index, JS transferred. Baseline: FCP 1.5 s, LCP 2.2 s, JS 1,124,049 bytes.
- Mobile with applied throttling, with and without Google Fonts blocked: FCP, LCP, TBT, time to interactive, JS start-up time. Baseline with fonts blocked: LCP 8.1 s, TBT 300 ms, TTI 7.8 s.

**Production, after deploy (owner):**
- `curl -H "Accept-Encoding: br"` on the new entry file: bytes on the wire. Baseline 1,521,530.
- DevTools Network on `/` with the cache disabled: JS transferred and the number of JS requests.
- PageSpeed Insights (mobile and desktop) on `/` before and after: LCP, TBT, Speed Index.
- `index.html` loading overlay: time to hidden, measured with the method from the A1 verification (CDP, 10 Mbps).

**Functional smoke test** (scratch backend with `REDIS_URL=` and a scratch database, or a staging check):
- **Signed out:** `/`, `/login`, `/register`, `/forgot-password`, `/user-manual` (open two chapters), `/demo`, the footer pages; a deep link to `/dashboard` → `/login`.
- **Sign in:** lands on `/dashboard`. Then visit:
  - Diary, Clients, a patient profile and each patient tab;
  - the clinical documentation workspace;
  - the note editor and body chart (Konva);
  - letters (Tiptap);
  - Reports and Dashboard charts;
  - Manage, including the clinic profile map (Leaflet);
  - Setup, Profile, invoice generation and outcome measures.
- **Print and email:** a note, a consent form and an outcome PDF.
- **Public token pages:** booking, confirm, cancel, rebook and client form.
- **Session:** sign out; the session-expiry modal; the subscription-ended modal; refresh on a nested patient route.
- **Stale-chunk test:** build A, open the app, build and serve B, then navigate in the old tab → one automatic reload, no blank screen.
- **Visual:** Leaflet map and phone input styling, checked against the current build.

---

## 10. Reproducibility (session scratchpad, not kept in the repository)
- A wrapper Vite config imports `frontend/vite.config.ts` and adds a plugin that writes chunk and module metadata to JSON. A second build added `build.sourcemap: true` for per-source minified bytes, using a small VLQ decoder.
- Node scripts compute chunk sizes (`zlib` gzip level 9 and brotli quality 11), the entry's static-import closure, and the per-route closures.
- A static server sends brotli quality 11 with range support and an SPA fallback.
- Lighthouse 12.8.2 runs from `~/.npm/_npx` with `CHROME_PATH` set to Brave; `--throttling-method=devtools` for mobile and `--preset=desktop` for desktop; `--blocked-url-patterns` for the Google Fonts runs.
- Production sizes come from `curl` with `Accept-Encoding` set to `br`, `gzip` and `identity` on the public entry file.

## 11. Decisions needed
1. ~~Approve A2-1 and A2-2 as the first implementation chunk.~~ Approved and implemented locally (2026-12-07); see §12. Next decision: commit and deploy, after the owner reviews.
2. Approve A2-3 (dynamic PDF imports) as the second chunk.
3. A2-4, A2-5, A2-6 and A2-7: approve, defer or reject each one. A2-4 and A2-7 change dependencies; A2-6 can change visuals.
4. Whether to schedule F-05 (Google Fonts) with A2, since it dominates mobile FCP once JavaScript is small.

---

## 12. Implementation results: A2-1 and A2-2 (2026-12-07)

**Status:** Implemented in the working tree and verified locally. **Not committed, pushed or deployed.** Production numbers are still to be measured (§9, "Production, after deploy").

### 12.1 What changed (Code)

| File | Change |
|---|---|
| `frontend/src/app/App.tsx` | The 54 page imports now load on demand through `lazyWithRecovery(...)`: 45 named exports via `.then((m) => ({ default: m.Name }))` and 9 default exports. `<Routes>` is wrapped in `<RouteChunkBoundary><Suspense fallback={<LoadingScreen />}>`. |
| `frontend/src/app/chunkLoadRecovery.ts` (new) | `isChunkLoadError`, `reloadOnceForChunkError` and `lazyWithRecovery` (§12.2). |
| `frontend/src/app/RouteChunkBoundary.tsx` (new) | An error boundary for chunk-load errors only, with a "This page couldn't load" screen and a **Reload page** button. It resets when the path changes. |
| `frontend/src/features/landing/data/manual-registry.ts` | The User Manual's 35 chapters already loaded lazily; they now use the same `lazyWithRecovery` (a one-line import change). |

**Unchanged** (checked with `git diff` and `git status`):
- **Static imports stay static:** `LandingPage`, every route guard from `./router`, the stores, `Toaster`, `FloatingNotificationsContainer`, `FeatureAccessGuard`, `SubscriptionEndedModal`, `LogoutConfirmModal` and `Analytics`.
- **Files not touched:** `main.tsx`, `index.html`, `vite.config.ts`, `vercel.json`, `package.json`, `package-lock.json`, the Google Fonts links (F-05), the PDF modules (A2-3), `Hero.tsx` and the five hero WebP files (A1). The WebP file sizes are unchanged.

### 12.2 Where the implementation differs from the proposal

**A2-2 mechanism.** The proposal suggested a `vite:preloadError` listener in `main.tsx`. Instead, A2-2 wraps `React.lazy` and catches the rejection of the `import()` call itself.
- **Why:** Vite asks for a route chunk twice, first as a `modulepreload` and then through `import()`. In testing, a single bad response to the preload alone did not break the page, because `import()` fetched the file again and succeeded (R1a in §12.5). The `import()` rejection is the event that actually breaks the page, so recovery responds to that.
- **How it works:**
  - Only errors that match the browser messages for a failed dynamic import or CSS preload count as chunk errors. Those are the Chromium, Firefox and Safari wording, Vite's "Unable to preload CSS", and `ChunkLoadError`.
  - On a chunk error the page reloads once. Before reloading, it writes a timestamp to `sessionStorage` (`malasakit:chunk-reload-at`).
  - **No second reload:** if another chunk error happens within 60 seconds of that timestamp, the page does not reload again. The error boundary shows the error screen instead.
  - **When it never reloads automatically:** when the browser is offline, or when `sessionStorage` is unavailable.
  - **Ordinary errors are rethrown,** so they behave exactly as before A2.

**Suspense fallback.** The fallback is the existing full-screen `LoadingScreen`, not a new small loader.
- **Why it doesn't flash:** React Router 7's `BrowserRouter` wraps navigation in `startTransition`. During in-app navigation React keeps the old page on screen until the new chunk arrives, so the fallback never appears (measured in §12.5).
- **When it does appear:** only on a full page load of a lazy route. That is where `App` already shows the same screen while `verifyAuth()` runs, so the two loading phases look like one.
- **Trade-off:** while a chunk downloads during in-app navigation, nothing shows that loading is under way (§12.7).

### 12.3 Build, lint and tests (Measured)

| Command (from `frontend/`) | Result |
|---|---|
| `npm run build` (`tsc -b` then `vite build`) | Exit 0, "✓ built in 6.11s". The "Some chunks are larger than 500 kB" warning remains; it now refers to the entry file, 633,458 bytes (§12.7). |
| `npx eslint src/app/App.tsx src/app/chunkLoadRecovery.ts src/app/RouteChunkBoundary.tsx src/features/landing/data/manual-registry.ts` | Exit 0, no problems |
| `npm run lint` (whole repository) | 515 problems (479 errors, 36 warnings), the same total as the 2026-12-07 baseline. None are in the changed files. |
| `npm test` | 31 tests: 31 pass, 0 fail |

### 12.4 Bundle sizes, before and after (Measured)

**Method:**
- Both builds were made with the analysis wrapper from §3.2, which imports `frontend/vite.config.ts`.
- **Before:** the §3.2 build of the working tree before A2.
- **After:** a build of the working tree with A2-1 and A2-2.
- The repository's own `npm run build` produced an entry of the same size, 633,458 bytes, and 212 JS files.
- Compressed sizes use Node `zlib`: gzip level 9 and brotli quality 11.

| Measure | Before | After | Change |
|---|---|---|---|
| JS chunks | 39 | 212 | — |
| **Initial JS for `/`, raw** (the entry, which has no static imports) | **5,551,799** | **633,458** | **−88.6%** |
| **Initial JS for `/`, gzip level 9** | **1,483,429** | **204,428** | **−86.2%** |
| **Initial JS for `/`, brotli quality 11** | **1,122,641** | **175,767** | **−84.3%** |
| Initial JS for `/`, Vercel brotli | 1,521,530 (measured, production) | about 176–238 KB (**Estimated**) | — |
| Total JS, raw | 6,206,312 | 6,228,944 | +0.4% |
| Total JS, gzip level 9 | 1,656,594 | 1,747,990 | +5.5% |
| Total JS, brotli quality 11 | 1,268,133 | 1,469,979 | +15.9% (small files compress less well) |
| Largest chunk, raw | 5,551,799 | 633,458 (the entry) | −88.6% |
| CSS files | 1 (270,131) | 3: main 251,316; `leaflet-*.css` 15,607; `style-*.css` 3,234 (phone input) | — |

- **Vercel estimate:** the low end is the local brotli size. The high end scales it by production's measured ratio (1,521,530 / 1,122,641 = 1.36). It is an estimate until production is measured.

**First view per route, after** (the entry plus the route's chunks, brotli quality 11, Measured). Before A2, every route was 1,122,641.

| Route | Bytes |
|---|---|
| `/` (landing) | 175,767 |
| `/login` | 179,775 |
| `/user-manual` | 181,564 |
| `/register` | 223,015 |
| `/dashboard` | 300,855 |
| `/book/:token` (patient portal) | 323,970 |
| `/diary` | 431,180 |
| Clinical documentation workspace | 757,560 |

**Still in the landing entry:** `react-dom` and `motion` (the hero's rotating word, A2-6). There is no PDF, rich-text, chart, canvas, map or phone-input code in the entry.

**Lighthouse was not re-run on the implementation build.** The Lighthouse numbers in §5 come from the prototype, which had the same page split; they are Prototype figures, not results for this implementation.

### 12.5 Browser tests (Measured)

**Setup** (session scratchpad, not in the repository):
- **Browser:** headless Brave 158, driven over the Chrome DevTools Protocol.
- **Build:** an env-free copy of the working-tree frontend, built twice:
  - build A;
  - build B, with every file name changed, to act as a later deployment.
- **Test server:** a Node server that acts like Vercel.
  - A missing file is answered with `index.html`, 200 `text/html`, like the `/(.*)` rewrite.
  - It proxies `/api` and `/media` to a scratch backend.
  - It can inject faults on matching files: answer with HTML, send a module that throws, or delay.
- **Scratch backend:**
  - database `pms_scratch_a2`;
  - `REDIS_URL` empty;
  - in-memory email and channels;
  - synthetic clinics, users and a patient (`.invalid` addresses);
  - the dev database was not used.

**Result:**
- **First full run:** 60 of 63 passed.
- **Three failures, all from the test harness, not the app:**
  - **R1:** the "once" fault hit only Vite's `modulepreload`, so `import()` succeeded and no reload was needed. The test was split into R1a and R1b.
  - **Sign-out:** the account menu is CSS-hidden until hover, so `innerText` was empty and the test never clicked. Fixed by using `textContent`.
  - **After sign-out:** failed only because the sign-out test before it had failed.
- **Re-run after the harness fixes:** 5 of 5 passed.

**Landing and signed-out routes**

| Check | Result |
|---|---|
| `/` downloads only the entry JS file (`index-*.js`) and Vercel Analytics; no route chunks | Pass |
| Direct load: `/login`, `/register`, `/forgot-password`, `/user-manual`, `/demo`, `/features`, `/pricing`, `/privacy-policy`, `/unauthorized` | Pass (9) |
| Signed out, direct load of `/dashboard`, `/patients/1/profile`, `/setup` → `/login`; `/no-such-page` → `/` | Pass (4) |
| Token routes: `/book/<valid token>` shows the clinic; invalid tokens on book, confirm, cancel, rebook, client-form show their own error pages | Pass (6) |
| Refresh on `/client-form/<invalid>` | Pass |

**Signed in (Owner)**

| Check | Result |
|---|---|
| Sign in → `/dashboard`; WebSockets open (occupancy, presence, notifications) | Pass (2) |
| In-app clicks on Diary, Clients, Contacts, Reports, Dashboard: no full page loads | Pass (5) |
| Router navigation across 7 patient tabs (profile, appointments, cases, invoices, documents, communications, settings) | Pass (7) |
| Direct load: `/diary`, `/clients`, `/patients/1/profile`, `/setup`, `/manage`, `/profile`, `/outcome-measures/builder`, `/clinical-notes` | Pass (8) |
| Refresh on `/clinical-notes` and on nested `/patients/1/cases` keeps the session | Pass (2) |
| `/` → `/dashboard` and `/login` → `/dashboard` (`PublicRoute`) | Pass (2) |
| **No loading flash:** with the Manage chunk delayed 1.5 s, sampled 30 times during navigation | Pass: 30 of 30 samples showed a page, 0 showed the loading screen |
| Sign out through the account menu → "Sign out?" modal → confirm → `/login`; then `/dashboard` → `/login` | Pass (2, re-run) |

**Other users' redirects**

| Check | Result |
|---|---|
| Staff with `must_change_password` → `/change-password`; direct `/dashboard` → `/change-password` | Pass (2) |
| Owner with clinic setup incomplete → `/clinic-setup`; direct `/diary` → `/clinic-setup` | Pass (2) |

**Chunk-load recovery**

| Test | What was simulated | Result |
|---|---|---|
| **R1a** | One HTML response for the Contacts chunk | Pass: the preload got the HTML, `import()` got the JS, and `/contacts` rendered with no reload and no error screen |
| **R1b** | The Clients chunk fails for the open page (preload and `import()` both get HTML), then works | Pass: exactly 1 automatic reload, then `/clients` renders, still signed in, with the guard timestamp set |
| **R2** | The Reports chunk always fails | Pass: exactly 1 automatic reload, then the error screen. No more reloads in the next 5 s. **Reload page** reloads once and shows the error again (no loop). With the fault removed, **Reload page** shows `/reports` |
| **R4** | The Profile chunk loads but throws an ordinary error | Pass: no reload and no chunk error screen. The app unmounts as it does for any uncaught render error, because there is no app-wide error boundary (pre-existing behaviour) |
| **R5** | One User Manual chapter chunk fails | Pass: one reload, then the chapter shows |
| **R6** | Browser offline, navigating to a page not yet loaded | Pass: the error screen, no automatic reload |
| **Stale tab** | Sign in on build A, then "deploy" build B (build A's files gone; `index.html` points to B) and click Diary in the old tab | Pass: the old Diary chunk got HTML, the page reloaded once, the entry became build B's, and `/diary` rendered. `/clients` then loaded from build B with the session kept |

### 12.6 Not tested
*Superseded (2026-12-07) by the final regression verification in §13: Firefox, mobile emulation, the CSS order of maps and phone inputs, print/PDF, email, rich text, the body chart and Lighthouse were tested there. Still not tested: Safari, real mobile devices, the session-expiry and subscription-ended modals, production.*
- **Browsers:** real Safari and Firefox; mobile devices.
  - The error-message patterns for those browsers come from their documented wording, not from tests.
- **Untriggered screens:** the session-expiry and subscription-ended modals were not triggered. They stay static and unchanged (Code).
- **Visual check of CSS order:** Leaflet maps and the phone input now get their CSS in separate files (§12.4) and were not compared visually with the earlier build.
- **Print and email flows,** the note editor and body chart, and letters. These pages load and render, but their PDF and editor actions were not exercised. Their code is unchanged.
- **Lighthouse** on this implementation, and **production** measurements.

### 12.7 Open risks
- **Entry still over 500 kB:** the entry is 633,458 bytes raw, mostly `react-dom` and `motion`, so the build warning stays. A2-6 (motion) is the next lever, and needs visual approval.
- **Request waterfall:** nested lazy layouts and their pages load one after another; for example, the patient profile layout and then the tab page. It can add a round trip on a cold first visit to those pages.
- **No progress indicator during in-app navigation:** the old page stays until the new chunk arrives. On a slow connection a click can seem to do nothing for a moment.
- **60-second window:** a second, unrelated chunk failure within 60 seconds of a reload shows the error screen instead of reloading again. That is intended (no loops), but it is visible to the user.
- **Local-only artifact:** `/_vercel/insights/script.js` gets the HTML fallback on the local test server. This is not an A2 effect; Vercel serves it in production.
- **More files to revalidate:** the browser now revalidates more files on repeat visits (cache headers are still `max-age=0, must-revalidate`).

---

## 13. Final regression verification (2026-12-07)

**Status:**
- Verification only. No application source, asset, dependency or configuration file was changed.
- **Not committed, pushed or deployed.**
- **Result labels:** **Pass**, **Fail** or **Not tested**.

**Builds compared:** both were made from env-free scratch copies of the working tree, using the project's own `vite.config.ts`.
- **A2:** the working tree; entry `index-BkKWqNSb.js`, the same build as in §12.
- **Baseline:** the same tree with `App.tsx` and `manual-registry.ts` restored from `HEAD` and the two new A2 files removed.
  - It has one 5,551,482-byte entry and one CSS file.
  - It contains the A1 hero change, so A1 does not affect the comparison.

**Backend and data:**
- A scratch backend: database `pms_scratch_a2`, `REDIS_URL` empty, in-memory email.
- Synthetic data: clinic X with a map location, a case, appointments and a second patient. All addresses use `.invalid`.
- The dev database was not used.
- Map tiles from openstreetmap.org were blocked in the Brave runs and loaded normally in the Firefox runs.

### 13.1 Browser compatibility

| Environment | Result | Notes |
|---|---|---|
| Brave 158 (Chromium), desktop | **Pass** | All of §12.5, plus §13.2 to §13.4 below |
| **Firefox Developer Edition 162** (already installed), headless, WebDriver BiDi | **Pass.** First run 19 of 20 checks; the one failure (R1b) was a test artefact (below), and its re-run passed | See the next table |
| Brave with iPhone emulation (390 × 844, device scale 3, touch, iPhone Safari user agent) | **Pass** (visual and CSS checks, §13.2) | Emulation only: Chromium's engine with an iPhone screen size, not Safari |
| **Safari** (27.2, installed) | **Not tested** | `safaridriver` answered "You must enable 'Allow remote automation' in the Developer section of Safari Settings". Turning that on is the owner's decision, so it was left off. Safari's error wording ("Importing a module script failed") is in the pattern but not tested. |
| Real phones and tablets, iOS Simulator | **Not tested** | No device was connected and Xcode's simulator tools are not installed |

**Firefox results:**
- **Routes:**
  - the landing page downloads only `index-*.js`;
  - signed out, `/dashboard` → `/login`;
  - `/book/<valid token>` shows the clinic;
  - `/client-form/<invalid>` shows "Link Unavailable";
  - sign-in → `/dashboard`;
  - in-app clicks on Diary, Clients and Contacts cause no full page loads;
  - a direct load and a refresh of `/patients/1/cases` keep the session.
- **Features:**
  - the body chart draws a pen stroke (154 ink pixels);
  - **Print Note → Download PDF** produces a `%PDF-` file of 691,826 bytes.
- **Recovery:**
  - **R1:** one failed response → 1 automatic reload → `/reports` renders.
  - **R2:** persistent failure → 1 reload, then the error screen. **Reload page** reloads once with no loop. Once the fault is removed, `/setup` renders.
  - **R4:** an ordinary module error → no reload.
  - **Stale tab:** build A → build B → 1 reload → build B's entry.
  - **Firefox's wording is matched:** its messages, "Loading module … was blocked because of a disallowed MIME type ("text/html")" and "TypeError: error loading dynamically imported module", were caught by the pattern.

**Difference found between the browser engines (not a defect):**
- **Chromium:** after a failed `modulepreload`, `import()` fetches the file again. So one bad response is absorbed with no reload (R1a in §12.5).
- **Firefox:** `import()` reuses the failed preload. So one bad response causes one automatic reload, after which the page loads.
- **Effect on the first Firefox run:** it used the Chromium test, which serves two bad responses. Both landed in separate page loads (the original and the reloaded one), so the guard showed the error screen after one reload, as designed. It was recorded as Fail.
- **Fix and re-run:** the test was re-run with one bad response and passed. That re-run is why the Firefox row above reads Pass.
- **Outcome in both browsers:** a page that works after one reload recovers, and a page that keeps failing stops at the error screen.

### 13.2 Visual regression: maps, phone input, CSS order

**Method:**
- Each screen was captured in both builds.
- Computed styles were compared for every visible element inside `.PhoneInput` and `.leaflet-container`: 28 properties each, including display, size, margins, padding, borders, colours, font, z-index, transform and cursor.
- Screenshots were compared with SSIM, where 1.000000 means identical.

| Screen | How it was opened | Desktop (1440 × 900) | Phone emulation (390 × 844) |
|---|---|---|---|
| `/register`, phone input | direct load, signed out | 0 style differences; SSIM 0.9957, from the animated background bubbles only | 0 differences; SSIM 1.000000 |
| Contacts → Add Contact (2 phone inputs) | direct load | 0; 1.000000 | 0; 1.000000 |
| Contacts → Add Contact | **in-app** from Dashboard (the route's CSS loads at run time) | 0; 1.000000 | 0; 1.000000 |
| Clients → Add Client (phone inputs) | direct load | 0; 1.000000 | 0; 1.000000 |
| Profile → Edit Profile (phone input) | direct load | 0; 1.000000 | 0; 1.000000 |
| Manage → Clinic Profile (Leaflet map, 40 elements) | direct load | 0; 1.000000 | 0 (37 elements); 1.000000 |
| Manage → Clinic Profile → Edit Profile (map and phone input) | **in-app** from Dashboard | 0; 1.000000 | 0; 1.000000 |
| Firefox: Add Contact, Clinic Profile edit, `/register` | in-app and direct | 0 style differences on all three | — |

**Results:**
- **Pass.**
- **Load order in A2:**
  - The two new CSS files load after the main CSS: `leaflet-*.css` with Leaflet pages, and `style-*.css` with the phone input.
  - They don't change the result, because the app's phone-input rules in `index.css` and the library rules set different properties. Tailwind's utilities sit in a cascade layer, which unlayered library CSS overrides whatever the file order.
- **Firefox screenshots:**
  - Their SSIM was 0.9988 to 0.9997.
  - The only differing pixels were the country flag in the phone input. The library loads that image from an external site, and in the baseline run it hadn't finished loading yet.
- **Portal branch map (`BranchLocationModal`): Not tested.**
  - With one branch, the portal never showed the "View pinned location on map" button.
  - The portal page did load `leaflet-*.css` correctly.

### 13.3 Feature regression (Brave; both builds, same steps)

| Workflow | What was checked | A2 | Baseline |
|---|---|---|---|
| **Body chart** (Konva) | Pen stroke drawn (124 ink pixels); Undo removes it (0); marker added (124 → 142); note with the chart finalizes (`POST /api/clinical-templates/notes/` 201) | Pass | Pass |
| **Print / PDF** (`PrintNoteModal`: jsPDF + html2canvas-pro) | Print Note modal opens. **Download PDF** saves `ClinicalNote_Xylo-Patient-X.pdf` starting with `%PDF-`. **Print Note** opens the PDF in a new tab (`blob:` URL) | Pass (432,495 bytes) | Pass (432,495 bytes, the same size) |
| **Email** (`SendNoteEmailModal`) | PDF attachment generated in the browser (2.1 s), recipient added, **Send Email** enabled, `POST …/email_note/` 200 (in-memory email) | Pass | Pass (2.0 s) |
| **Rich text: letter template** (Tiptap, Manage) | Title and text typed. **Bold** wraps the text in `<strong>`; the Client merge-field menu opens; `POST /api/letters/templates/` 201 | Pass | Pass |
| **Rich text: clinical letter** (Tiptap, workspace) | The template opens in the letter editor, text is added, and the letter saves (`POST /api/letters/letters/generate/` 201) | Pass | Pass |
| **Consent form signature** (Data Privacy Form) | Signature drawn on the canvas and saved (`POST …/create_consent_document/` 201) | Pass | Pass (second synthetic patient; the A2 run had completed the first patient's form) |
| Outcome-measure PDF (`outcomes/utils/pdf.ts`), consent-form email (`SendConsentFormModal`), legacy `SendClinicalNoteModal` | — | **Not tested** (they need an outcome measure set up in the clinic library) | **Not tested** |

**Screenshots and errors:**
- Body chart: identical screenshots (SSIM 1.000000).
- Print modal: SSIM 1.000000.
- Email modal: SSIM 0.999987.
- Letter editor: the differences are the typed test text and the panel's scroll position.
- No console errors in either build.

### 13.4 Navigation under throttling (Brave, DevTools "Slow 4G")

**Conditions:**
- Slow 4G: 562.5 ms round trip, about 1.4 Mbps down.
- Cache disabled, so every page's code is fetched cold.
- The page was sampled every 100 ms.

| Navigation | A2: time to the new page | Baseline | During the wait (A2) |
|---|---|---|---|
| Dashboard → Contacts (menu) | 1.9 s | 0.02 s | Old page stays fully shown (18 of 19 samples); no loading screen |
| Dashboard → Reports (menu) | 1.8 s | 0.05 s | Same |
| Dashboard → Diary (menu) | 5.7 s | 0.12 s | Old page shown for all 55 samples; no blank screen |
| Clients → Diary, typing in the Clients search box while waiting | 4.7 s | 0.03 s | **Typing worked**; the main thread answered within 7 ms |
| Patient cases → clinical documentation workspace | 6.3 s | 1.3 s | 49 samples showed the old page, then 12 showed the page's own data loader, which the baseline also showed |
| Dashboard → Diary, then Contacts 300 ms later | 6.2 s (Contacts) | 0.5 s | The **second click wins**: Contacts appears, not Diary. But it took 6.2 s against 1.9 s for Contacts alone, because the abandoned Diary download kept using the connection. |

**Assessment:**
- **The existing page stays usable:** no blank screen, no loading screen, and typing and clicking work.
- **The delay is noticeable and can be confusing on a slow connection:**
  - The **address bar changes at once** (about 20 ms), but the **page and the highlighted menu item stay on the old page** until the code arrives. The menu still shows "Dashboard" for 5.7 s on the way to Diary.
  - There is no sign that anything is happening.
  - A user who clicks again on another item waits for the first download too.
- **Both builds pay only once:** a page already visited in the same tab opens immediately.
- **Baseline comparison:** the baseline is instant here only because it downloaded every page upfront. That costs it on first load (§13.5).
- **No loading indicator was added** (not approved). Options, if wanted:
  - a thin progress bar while a route chunk loads;
  - prefetching likely next pages after sign-in, such as Diary and Clients.

### 13.5 Lighthouse (local, Measured)

**Setup:**
- Lighthouse 12.8.2 from the existing npx cache, with headless Brave 158.
- Page `/`, served by a local static server with brotli quality 11 and range support. Each build was on its own port.
- Three runs per configuration, alternating base and A2. No other test was running.
- **Desktop:** `--preset=desktop`.
- **Mobile:** default mobile emulation with `--throttling-method=devtools`.
- **"Fonts blocked":** the same mobile settings, with the Google Fonts URLs blocked to remove that third-party delay (F-05).
- The table shows medians, with the three runs in brackets.

| Metric | Desktop: baseline | Desktop: A2 | Mobile: baseline | Mobile: A2 | Mobile, fonts blocked: baseline | Mobile, fonts blocked: A2 |
|---|---|---|---|---|---|---|
| Performance score | 83 (71/83/83) | 87 (87/95/81) | 39 (39/36/40) | **65** (65/67/65) | 51 (51/51/52) | **84** (84/62/85) |
| FCP | 1.56 s | 1.02 s | 3.91 s | 3.57 s | 1.67 s | 1.64 s |
| **LCP** | 2.16 s | **1.50 s** | 9.95 s | **4.12 s** | 8.80 s | **3.03 s** |
| **TBT** | 0 ms | 0 ms | 951 ms | **307 ms** | 700 ms | **340 ms** |
| **TTI** (from the `metrics` audit) | 2.17 s | **1.51 s** | 13.31 s | **4.29 s** | 8.31 s | **5.58 s** |
| Speed Index | 1.65 s | 2.12 s | 7.57 s | 7.32 s | 6.59 s | 3.62 s |
| **JS transferred** | 1,124,562 | **177,677** | 1,124,562 | **177,677** | 1,124,562 | **177,677** |
| Total bytes | 2,132,389 | 1,179,773 | 3,046,767 | 2,093,898 | 2,834,505 | 1,881,637 |
| Unused JS (Lighthouse) | 908,786 | 77,993 | 907,977 | 77,166 | 907,977 | 77,166 |
| JS start-up time | 110 ms | 74 ms | 1,074 ms | 1,030 ms | 1,162 ms | 1,055 ms |

**Notes:**
- **Variance:**
  - Desktop Speed Index varies from run to run in both builds (baseline 1.56 to 9.17 s; A2 1.11 to 2.52 s), so its median is not a reliable comparison.
  - One A2 fonts-blocked run was an outlier (TBT 903 ms, score 62).
- **JS start-up time barely changed** (1,074 → 1,030 ms on mobile). Lighthouse counts all script work attributed to the page in that audit, not only the entry file's size. TBT and TTI are the better measure of main-thread blocking, and both improved.
- **JS requests on `/`:** 2 in both builds, the entry and the local `/_vercel/insights` fallback.
- **These are local measurements on one machine, not production.** No production improvement is claimed.
- **Production is estimated, not measured:** Vercel's brotli is weaker than quality 11 (§3.3), so the A2 entry is estimated at about 176 to 238 KB over the wire.

### 13.6 Final integrity checks (Measured)

| Check | Result |
|---|---|
| `npm run build` (from `frontend/`) | Exit 0, "✓ built in 14.43s". Entry `index-B_ckmzE9.js` is 633,458 bytes; 212 JS files. The 500 kB warning remains, for the entry. |
| `npm test` | 31 tests: 31 pass, 0 fail |
| `npx eslint` on the 4 changed or new files | Exit 0 |
| `npm run lint` (whole repository) | 515 problems (479 errors, 36 warnings), the same as the baseline |
| `git status` / `git diff --stat` | Changed: `App.tsx`, `manual-registry.ts`, `Hero.tsx` (A1) and five docs. New: `chunkLoadRecovery.ts`, `RouteChunkBoundary.tsx`, the A2 proposal, the R-29 checklist, five WebP files and `.claude/settings.json`. Nothing staged. |
| Dependencies and configuration | `package.json`, `package-lock.json`, `vite.config.ts`, `index.html`, `vercel.json`, the tsconfig files, `eslint.config.js`, `main.tsx`, `index.css` and `backend/`: no differences (`git diff --quiet` exit 0) |
| A1 hero | The `Hero.tsx` diff is the A1 change only (`src`, `srcSet` with 5 widths, `sizes`, `width`/`height`, `decoding`, `fetchPriority`). WebP sizes are unchanged: 127,296; 325,518; 496,210; 978,460; 1,713,704 bytes. |
| PDF libraries and other deferred targets | Not changed: A2-3 to A2-7 and F-05 are untouched |
| `.claude/settings.json` | Not opened or changed by this work. Its modification time changed at 8:52 PM during this session; that was not from any command run here, possibly a permission approval in Claude Code. **Owner to check.** |

### 13.7 Summary of results

| Group | Pass | Fail | Not tested |
|---|---|---|---|
| Browsers | Brave desktop; Firefox 162 (19 of 20 first run, the failure a test artefact that passed on re-run); Brave phone emulation | — | Safari (needs a setting enabled); real phones and tablets |
| Visual and CSS order | 8 screens on desktop and 8 on phone emulation in Brave; 3 in Firefox; 0 style differences | — | Portal branch map modal |
| Features | Body chart, print/PDF, print tab, email, letter template, clinical letter, consent signature (both builds) | — | Outcome PDF; consent-form email; legacy note email modal |
| Navigation | Old page stays usable; second click wins | — (UX finding, not a defect: delay with no feedback; §13.4) | — |
| Lighthouse | Run, 3 × 3 per build | — | Production |
| Integrity | Build, tests, targeted lint, diff scope, A1 unchanged | — | — |

### 13.8 Unresolved issues and incidental findings
- **Navigation feedback (A2 trade-off, needs an owner decision):**
  - On slow connections, opening a page for the first time takes 1.8 to 6.3 s with no visible sign, while the address bar already shows the new path.
  - Options: a route progress bar, prefetching likely pages, or both. Neither is implemented.
- **Safari is untested.** Enabling Safari's "Allow remote automation" would let the same checks run.
- **Pre-existing backend issue (not A2):** saving a letter template whose name the clinic already uses returns **500**. The cause is an `IntegrityError` on `unique_letter_template_version_per_clinic`; it should be a validation message. It was seen once in the scratch backend when a test reused a title, and is recorded in FEATURES.md (Letters).
- **Carried over from §12.7:**
  - the entry is still above 500 kB;
  - nested lazy layouts load one after another;
  - the 60-second guard window;
  - more files to revalidate with `max-age=0`.
