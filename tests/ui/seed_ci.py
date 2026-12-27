"""Seed a live CI/dev server with the fixtures the UI harness needs.

Run with BASE pointing at a freshly booted server (SQLite, empty DB):
creates the four roles + a vulnerable ZIP scan with a dependency finding +
a ticket + chat messages. Prints the fixture summary as JSON on stdout.
"""

import io
import json
import os
import sys
import zipfile

import httpx

BASE = os.environ.get("BASE", "http://127.0.0.1:8123")
PW = "correct-horse-9"


def call(method, path, token=None, expect=None, **kw):
    headers = kw.pop("headers", {})
    if token:
        headers["Authorization"] = f"Bearer {token}"
    r = httpx.request(method, BASE + path, headers=headers, timeout=60, **kw)
    if expect and r.status_code not in expect:
        print(f"seed: {method} {path} -> {r.status_code} {r.text[:200]}", file=sys.stderr)
        raise SystemExit(1)
    return r


def register(email, password=PW):
    call("POST", "/api/auth/register", json={
        "email": email, "full_name": "T " + email.split("@")[0], "password": password,
        "accept_terms": True})
    r2 = call("POST", "/api/auth/login", json={"email": email, "password": password})
    tok = r2.json()["access_token"]
    # seeded fixtures represent EXISTING users — mark onboarding complete so
    # the §17 wizard does not reroute the UI harness mid-flow
    call("PATCH", "/api/auth/onboarding", token=tok,
         json={"display_name": email.split("@")[0]})
    return tok, r2.json()["user"]["id"]


out = {"base": BASE}

# super admin (boot env of the CI server)
r = call("POST", "/api/auth/login", json={"email": "owner@ci.dev", "password": "Sup3r-Str0ng-Pass!"})
out["super"] = r.json()["access_token"]

# staff + user accounts
for role, email in (("admin", "ci-admin@test.dev"), ("developer", "ci-dev@test.dev"),
                    ("support", "ci-support@test.dev"), ("user", "ci-user@test.dev")):
    tok, uid = register(email)
    call("PATCH", f"/api/admin/users/{uid}", token=out["super"],
         json={"role": role}, expect=(200,))
    out[role] = tok
    out[role + "_id"] = uid

# vulnerable ZIP scan for the user (static + dependency findings)
buf = io.BytesIO()
with zipfile.ZipFile(buf, "w") as z:
    z.writestr("app.py",
               "import sqlite3\n"
               "def q(user):\n"
               "    c = sqlite3.connect('x.db')\n"
               "    return c.execute('SELECT * FROM users WHERE name = ' + user)\n")
    z.writestr("requirements.txt", "flask\nrequests>=2\ndjango==4.2\n")
buf.seek(0)
r = call("POST", "/api/scans/upload", token=out["user"],
         files={"file": ("seed-project.zip", buf.read(), "application/zip")}, expect=(200,))
scan = r.json()
out["scan_id"] = scan["id"]
out["finding_count"] = len(scan["findings"])

# a ticket owned by the user
r = call("POST", "/api/tickets", token=out["user"],
         json={"subject": "Seed ticket", "message": "seeded for the UI harness"}, expect=(201,))
out["ticket_id"] = r.json()["id"]

# a project owned by the user; admin posts the first chat message (unread)
r = call("POST", "/api/projects", token=out["user"],
         json={"name": "Seed Project", "description": "seeded"}, expect=(201,))
out["project_id"] = r.json()["id"]
call("POST", f"/api/projects/{out['project_id']}/messages", token=out["admin"],
     json={"body": "seed: hello from the platform"}, expect=(201,))

print(json.dumps(out))
