/**
 * k6 load scenarios for AegisReview — run against an EPHEMERAL instance
 * (booted in CI with its own Postgres + Redis), never against production.
 *
 * Scenarios:
 *   1. baseline   — steady normal traffic (read-mostly browsing)
 *   2. ramp       — increasing concurrency to find the knee
 *   3. spike      — sudden burst (traffic-spike resilience)
 *
 * Every VU registers its own session (login) once, then walks the same
 * pages the SPA calls on a dashboard visit. Snippet scans exercise the
 * deterministic engine (CPU-bound, no external network).
 *
 * Usage:
 *   BASE=http://127.0.0.1:8123 k6 run scripts/loadtest/k6-smoke.js
 *
 * Env: BASE (required), DEMO_EMAIL, DEMO_PASSWORD, N_USERS (ramp max),
 *      DURATION (per-scenario, e.g. 30s).
 */

import http from 'k6/http';
import { check, sleep } from 'k6';
import { Rate, Trend } from 'k6/metrics';
import { textSummary } from 'https://jslib.k6.io/k6-summary/0.0.3/index.js';

const BASE = __ENV.BASE || 'http://127.0.0.1:8123';
const EMAIL = __ENV.DEMO_EMAIL || 'demo@aegis.dev';
const PASSWORD = __ENV.DEMO_PASSWORD || 'aegis-demo-2024';
const N_USERS = Number(__ENV.N_USERS || 30);
const DURATION = __ENV.DURATION || '30s';

const errorRate = new Rate('http_errors');
const apiLatency = new Trend('api_latency', true);

const VULN = `
import sqlite3, os, hashlib, pickle
def find_user(name):
    conn = sqlite3.connect("app.db")
    cur = conn.cursor()
    cur.execute("SELECT * FROM users WHERE name = '%s'" % name)
    return cur.fetchall()
API_KEY = "ak_live_9f8e7d6c5b4a3f2e1d0c7b6a5f4e3d2c"
def run(cmd):
    os.system("ls " + cmd)
def h(pw):
    return hashlib.md5(pw).hexdigest()
def load(data):
    return pickle.loads(data)
`;

export const options = {
  scenarios: {
    baseline: {
      executor: 'ramping-vus',
      startVUs: 2,
      stages: [
        { duration: Math.floor(parseInt(DURATION) / 3) + 's', target: 5 },
        { duration: DURATION, target: 5 },
        { duration: '5s', target: 0 },
      ],
      gracefulStop: '5s',
      exec: 'browse',
    },
    ramp: {
      executor: 'ramping-arrival-rate',
      startRate: 2,
      timeUnit: '1s',
      preAllocatedVUs: 60,
      stages: [
        { duration: '10s', target: 5 },
        { duration: '20s', target: 15 },
        { duration: '20s', target: Math.max(20, Math.floor(N_USERS / 2)) },
        { duration: '10s', target: 0 },
      ],
      startTime: '5s',
      exec: 'browse',
    },
    spike: {
      executor: 'ramping-arrival-rate',
      startRate: 2,
      timeUnit: '1s',
      preAllocatedVUs: 80,
      stages: [
        { duration: '5s', target: 5 },
        { duration: '10s', target: Math.max(40, N_USERS * 2) }, // sudden burst
        { duration: '15s', target: Math.max(40, N_USERS * 2) },
        { duration: '10s', target: 0 },
      ],
      startTime: '70s',
      exec: 'browse',
    },
  },
  thresholds: {
    http_req_failed: ['rate<0.05'],          // <5% failures under load
    'http_req_duration{name:GET /api/stats}': ['p(95)<1000'],
    'http_req_duration{name:POST /api/scans/snippet}': ['p(95)<3000'],
  },
};

/* One real browser session logs in once and reuses the JWT — so does the
   load model. k6 module scope is per-VU, so this caches the token per VU.
   (The first run logged in on every iteration: bcrypt saturated the runner
   CPU and inflated every p95 — documented in LOAD_TEST_REPORT.md.) */
let _token = null;

function login() {
  if (_token) return _token;
  const res = http.post(`${BASE}/api/auth/login`,
    JSON.stringify({ email: EMAIL, password: PASSWORD }),
    { headers: { 'Content-Type': 'application/json' }, tags: { name: 'POST /api/auth/login' } });
  const ok = check(res, { 'login ok': (r) => r.status === 200 });
  if (!ok) return null;
  _token = res.json('access_token');
  return _token;
}

/* k6 v1.x: end-of-test export via handleSummary (CLI --summary-export was
   removed). Writes summary.json next to the script invocation for the CI
   packaging step, plus the human-readable text summary to stdout. */
export function handleSummary(data) {
  return {
    'summary.json': JSON.stringify(data, null, 2),
    stdout: textSummary(data, { indent: ' ', enableColors: false }),
  };
}

export function browse() {
  const token = login();
  if (!token) { errorRate.add(1); return; }
  const H = { headers: { Authorization: `Bearer ${token}` } };

  const paths = [
    ['GET', '/api/stats', 'GET /api/stats'],
    ['GET', '/api/scans?limit=20', 'GET /api/scans'],
    ['GET', '/api/projects', 'GET /api/projects'],
    ['GET', '/api/findings?limit=200', 'GET /api/findings'],
    ['GET', '/api/notifications', 'GET /api/notifications'],
  ];
  for (const [method, path, tag] of paths) {
    const res = http.request(method, `${BASE}${path}`, null, Object.assign({}, H, { tags: { name: tag } }));
    const ok = check(res, { [`${path} 2xx`]: (r) => r.status >= 200 && r.status < 300 });
    errorRate.add(!ok);
    apiLatency.add(res.timings.duration);
    sleep(0.3);
  }

  // CPU-bound engine work through the real endpoint (no external network)
  const scan = http.post(`${BASE}/api/scans/snippet`,
    JSON.stringify({ code: VULN, filename: 'load.py', language: 'python' }),
    Object.assign({}, H, {
      headers: Object.assign({ 'Content-Type': 'application/json' }, H.headers),
      tags: { name: 'POST /api/scans/snippet' },
    }));
  check(scan, { 'scan ok': (r) => r.status === 200 || r.status === 201 });
  errorRate.add(!(scan.status === 200 || scan.status === 201));
  sleep(1);
}
