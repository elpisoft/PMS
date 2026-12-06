# Phase 1 preparation: instrumentation and baseline measurement

**Status:** Proposed (preparation only). Phase 1 is **not started**; nothing here has been implemented, requested from Render or run against production.
**Date:** 2026-12-04
**Update 2026-12-06:** Phase 0 was deployed on 2026-12-06 (owner-reported; not verified in production), so the first entry condition is met once the new log lines are confirmed clean. Everything else below is still pending. Readiness summary: [project status and roadmap](../PROJECT_STATUS_AND_ROADMAP.md), sections 10 (R-07) and 13.
**Purpose:** list exactly what is needed before Phase 1 can start, so the baseline is measured once, safely, and without guesses. Back to the [summary](EXECUTIVE_SUMMARY.md) · [roadmap, Phase 1](OPTIMIZATION_ROADMAP.md#phase-1--instrumentation-and-baseline) · [testing strategy](PERFORMANCE_TESTING_STRATEGY.md)

Nothing in this note is a measurement. Values marked "from the repository" were read in the code; everything else must come from the owner or the dashboards.

---

## 1. What Phase 1 will produce (reminder)

| Task | Output |
|---|---|
| 1.1 Request timing | Per-request total time, database time and query count (middleware); a one-line summary per request without query strings or bodies |
| 1.2 Production metrics review | The facts in section 2, recorded once |
| 1.3 Database statistics | `pg_stat_statements` on staging; on production only if the plan allows and the owner approves |
| 1.4 Core Web Vitals | LCP, INP and CLS at p75, mobile and desktop separately |
| 1.5 Staging with synthetic data | The environment in section 5 and a guarded seeding command |
| 1.6 Baseline report | The before figures for every journey and the top 20 endpoints |

## 2. Production metrics to collect (read-only)

Collect each item once, record the date and the deployed commit, and store the result with the audit documents. **Numbers and graphs only: no log lines, no patient data, no environment variable values.**

### 2.1 Web service (Render)

| Metric | Definition | Window | Source |
|---|---|---|---|
| Plan and instance type | CPU and memory per instance; instance count; autoscaling on or off | Current | Service settings |
| Region | Region of the web service, the database and Redis | Current | Service pages |
| CPU | Mean and maximum per hour | Longest available, at least 14 days | Metrics tab |
| Memory | Mean and maximum against the instance limit | Same | Metrics tab |
| Restarts | Count and dates of restarts and out-of-memory events | Same | Events |
| HTTP traffic | Requests per minute at the peak hour; response time p50, p95, p99; share of 5xx | Same | Metrics tab, if the plan shows them (to confirm); otherwise from task 1.1 after deployment |
| Deploys | Date and commit of each deploy | Last 90 days | Events / deploy history (also needed for the [log privacy assessment](../security/2026-12-04-log-privacy-assessment.md)) |
| Start command and worker count | The command Render runs; the number of workers | Current | Service settings (the repository's `gunicorn.conf.py` defaults to 2 Uvicorn workers, timeout 120 s, keep-alive 5 s, recycle after 1,000 ± 100 requests) |
| Other services | Whether a Celery worker, Celery beat or a cron job service exists, with plan and region | Current | Workspace service list |

There is no `render.yaml` in the repository, so the service setup exists only in the dashboard. Last owner-confirmed sizes (2026-11-14, see ARCHITECTURE, Hosting): Web Service Starter, PostgreSQL Basic-256mb, Key Value Starter; reconfirm, and add the workspace plan, which sets log retention and request-log availability.

### 2.2 Database

| Metric | Definition | Source |
|---|---|---|
| Provider, plan, PostgreSQL version | Memory, storage limit and connection limit (`max_connections`) | Database page |
| Connections | Peak connections in use over at least 14 days, against the limit | Database metrics, or `pg_stat_activity` (read-only) |
| Statement statistics | Whether `pg_stat_statements` is installed or can be enabled on this plan | Database page, or `SELECT extname FROM pg_extension` |
| Size | Total size; the 10 largest tables by size and estimated rows (`pg_class.reltuples`, no row data) | Read-only catalogue query |
| Health | Cache hit ratio, deadlocks, temporary files (`pg_stat_database`) | Read-only statistics view |

Every query is read-only and must be listed and approved before it is run. None reads a patient table's rows.

### 2.3 Redis

One `REDIS_URL` serves three things in production (from the repository): the Django cache, the Channels layer for WebSockets and the Celery broker and result backend.

| Metric | Source |
|---|---|
| Provider, plan, region, memory limit, eviction policy | Redis page |
| Peak memory used, connected clients, evicted keys, keyspace hits and misses | Redis metrics or `INFO memory`, `INFO stats`, `INFO clients` (read-only) |

### 2.4 Frontend (Vercel)

| Metric | Source |
|---|---|
| Plan; whether Speed Insights or Web Analytics is available and switched on | Vercel project settings |
| If on: LCP, INP, CLS at p75 by device, last 28 days | Speed Insights |
| Production build size | Rebuilt locally from the deployed commit (no access needed) |

### 2.5 Usage profile (owner)

Needed to size staging data and load tests; the strategy's volumes are placeholders until these replace them.

- Number of clinic groups, branches, active staff per day, patients, appointments per branch per day at the busiest time, clinical notes per day.
- Peak hours (Asia/Manila, for example 9:00 AM to 12:00 PM) and the most staff signed in at once.
- Devices, browsers and connections in clinics (desktop or mobile, fibre or mobile data).
- Response time from a clinic to the API: browser timings only. **Do not share HAR files**: they contain sign-in tokens and patient data.

## 3. Access needed

| Access | Least privilege | Purpose |
|---|---|---|
| Render | View-only access to the web service, database, Redis and any worker. If no role can view metrics without also changing settings or seeing environment values, the owner shares screenshots or exports instead. Render's documentation reviewed does not list role permissions; to confirm. | 2.1–2.3 |
| Render logs | ~~Only after Phase 0 is deployed.~~ Superseded (2026-12-06): Phase 0 is deployed. Read only lines written **after** the deployment; earlier lines may still hold clinical content until Render's retention removes them, and they are subject to the privacy contact's evidence decision. | 1.1 verification |
| PostgreSQL | A read-only role with statistics access (PostgreSQL's `pg_read_all_stats` gives statistics without table data), if the provider allows creating it; otherwise the owner runs the approved queries | 2.2 |
| Redis | Dashboard metrics, or the owner runs `INFO` | 2.3 |
| Vercel | Project viewer | 2.4 |
| Owner knowledge | Aggregate counts and clinic sizes | 2.5 |

## 4. Configuration details to confirm (names only, never values)

From the repository, these settings affect performance or measurement. Confirm for production whether each is set and, where it is not secret, its value:

| Name | What to confirm |
|---|---|
| `DEBUG` | Off in production (it switches storage, the Channels layer and security settings) |
| `WEB_CONCURRENCY` | Worker count (default 2) |
| `DATABASE_URL` | Provider and region only, never the value |
| `REDIS_URL` | Set or not (if empty, the cache is per worker and the Celery broker falls back to localhost) |
| `DJANGO_ALLOWED_HOSTS`, `FRONTEND_URL`, `RENDER_EXTERNAL_HOSTNAME` | Hostnames, for the cross-origin preflight question |
| `SMS_REMINDERS_ENABLED`, `EMAIL_BACKEND` | Which background sends run |
| `CLOUDINARY_URL` | Set (media storage) |
| `VITE_API_BASE_URL`, `VITE_WS_URL` (Vercel) | Which API and socket hosts the frontend uses |

Fixed in code, for the record: `CONN_MAX_AGE` 0 with health checks; `apps` and `django` loggers at INFO to the console; `TIME_ZONE` and `CELERY_TIMEZONE` Asia/Manila; reminders scheduled by both Celery beat and django-crontab (finding F-26; which actually runs on Render is unknown).

## 5. Staging requirements

| Requirement | Detail |
|---|---|
| Services | Web, PostgreSQL and Redis of its own; a Celery worker and beat only if production has them |
| Comparability | Same instance types and region as production where possible; otherwise record every difference next to each result |
| Isolation | Its own `SECRET_KEY` and `FIELD_ENCRYPTION_KEY` (so production tokens and encrypted data are useless there), database and Redis. Never shared with production or with local development (the dev Redis is not namespaced) |
| Mode | `DEBUG` off, so middleware, storage, sockets and security match production |
| No outside effects | SMS off; email to the console or a sandbox; payment, SMS and reCAPTCHA in test mode or blank; a separate Cloudinary folder or account; a different gateway registration secret |
| Data | Synthetic only, from a seeding command that refuses any database not named for staging ([strategy §5](PERFORMANCE_TESTING_STRATEGY.md#5-synthetic-data-requirements-staging)). No production copies; anonymised production data only with the DPO's approval |
| Frontend | A Vercel preview pointing at the staging API and sockets, so the cross-origin path matches production |
| Accounts | Test users for Owner, Branch Manager, Practitioner and Staff, with synthetic emails |
| Database statistics | `pg_stat_statements` enabled (it needs `shared_preload_libraries`; check the provider supports it) |
| Load generator | Run from or near the Philippines, or record its location |
| Lifetime and cost | Owner approval; it can be removed after Phase 6 |

## 6. Constraints on the instrumentation itself

- **Timing middleware (1.1):** record method, route pattern, status, total time, database time and query count. No query strings, bodies, headers, user emails or tokens; keep `ScrubSensitiveFilter` on its handler.
- **`Server-Timing` header:** always on staging; on production only if the owner approves (it shows timings to any client).
- **Log volume:** Render drops lines above 6,000 per minute per instance; summarise or sample if traffic approaches that.
- **Web vitals (1.4):** report route templates (for example `/clients/:id`), never real URLs (ids, and print URLs carry tokens today; see the [token investigation](../security/2026-12-04-print-url-token-investigation.md)), and no user identifiers.
- **Overhead:** measure the middleware's own cost on staging before enabling it in production.

## 7. Decisions needed before Phase 1

1. Approve read-only production observation: who, which access, for how long.
2. Approve staging: creation, plan and cost.
3. `pg_stat_statements`: staging yes or no; production yes or no (if the provider supports it).
4. Core Web Vitals source: Vercel Speed Insights (plan and cost) or a self-hosted `web-vitals` endpoint.
5. `Server-Timing` in production: yes or no.
6. Real clinic sizes for synthetic data.
7. ~~Deploy Phase 0 before the baseline. Separate approval.~~ Superseded (2026-12-06): Phase 0 deployed.

## 8. Entry checklist

- [x] Phase 0 deployed (2026-12-06, owner-reported); confirm new log lines are clean
- [ ] Section 2 facts collected (numbers and graphs only)
- [ ] Section 3 access in place
- [ ] Section 4 configuration confirmed
- [ ] Staging up per section 5 (seeding is part of Phase 1)
- [ ] Section 7 decisions recorded
- [ ] Owner approval to start Phase 1
