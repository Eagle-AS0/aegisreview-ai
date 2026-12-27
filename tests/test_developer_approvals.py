"""Developer approval & granular permission management — full workflow.

Covers the spec journey with separate accounts: registration as Developer
(plain USER + pending application, never self-granted) → Super Admin queue
(summary/detail/history) → approve with a permission subset → effective
permissions enforced on developer endpoints → granular revoke → suspend →
reactivate → full revoke + re-apply. Plus the security boundaries:
self-approval, role tampering at registration, non-admin access to every
management endpoint, cross-user isolation, suspended/revoked denial, the
verdict permission gate, assignment exclusion for suspended developers, and
protection of the Super Admin account itself.
"""
from __future__ import annotations

import uuid

import pytest

PW = "correct-horse-9"
SUPER_EMAIL = "devmgmt-super@test.dev"
SUPER_PW = "Sup3r-Str0ng-Pass!"
BASELINE = ["ai.config.own", "reviews.request.own"]  # plain USER permission set

VULN = "import os\n\ndef run(user_input):\n    os.system(\"ls \" + user_input)\n"


def login(client, email, password=PW):
    r = client.post("/api/auth/login", json={"email": email, "password": password})
    assert r.status_code == 200, r.text
    return {"Authorization": "Bearer " + r.json()["access_token"]}


def uniq(tag):
    return f"devmgmt-{tag}-{uuid.uuid4().hex[:8]}@test.dev"


def register_developer(client, email, requested=None):
    r = client.post("/api/auth/register", json={
        "email": email, "full_name": "Dev Applicant", "password": PW,
        "accept_terms": True, "role": "developer",
        "developer": {"headline": "Security tinkerer",
                      "requested_permissions": requested},
    })
    assert r.status_code in (200, 201), r.text
    return login(client, email), r.json()["user"]["id"]


def register_user(client, email):
    r = client.post("/api/auth/register", json={
        "email": email, "full_name": "Plain User", "password": PW,
        "accept_terms": True})
    assert r.status_code in (200, 201), r.text
    return login(client, email), r.json()["user"]["id"]


@pytest.fixture(scope="module")
def super_h(client):
    from aegis.api.app import ensure_admin_from_env
    from aegis.config import settings

    old = (settings.SUPER_ADMIN_EMAIL, settings.SUPER_ADMIN_PASSWORD,
           settings.SUPER_ADMIN_NAME)
    settings.SUPER_ADMIN_EMAIL = SUPER_EMAIL
    settings.SUPER_ADMIN_PASSWORD = SUPER_PW
    settings.SUPER_ADMIN_NAME = "Root"
    try:
        ensure_admin_from_env()
    finally:
        (settings.SUPER_ADMIN_EMAIL, settings.SUPER_ADMIN_PASSWORD,
         settings.SUPER_ADMIN_NAME) = old
    return login(client, SUPER_EMAIL, SUPER_PW)


def create_staff(client, super_h, email, role):
    r = client.post("/api/admin/users", headers=super_h, json={
        "email": email, "full_name": "Staff " + role, "password": PW, "role": role})
    assert r.status_code in (201, 409), r.text
    return login(client, email)


def find_request(client, super_h, email):
    r = client.get("/api/admin/developer-requests", headers=super_h)
    assert r.status_code == 200, r.text
    matches = [row for row in r.json() if row["user"]["email"].lower() == email.lower()]
    assert len(matches) == 1, f"expected one request for {email}"
    return matches[0]


def me(client, headers):
    r = client.get("/api/auth/me", headers=headers)
    assert r.status_code == 200, r.text
    return r.json()


def own_request(client, headers):
    r = client.get("/api/auth/developer-request", headers=headers)
    assert r.status_code == 200, r.text
    return r.json()


def approve(client, super_h, req_id, permissions=None):
    body = {} if permissions is None else {"permissions": permissions}
    r = client.post(f"/api/admin/developer-requests/{req_id}/approve",
                    headers=super_h, json=body)
    assert r.status_code == 200, r.text
    return r.json()


def make_approved_developer(client, super_h, tag, permissions=None):
    email = uniq(tag)
    headers, user_id = register_developer(client, email)
    req = find_request(client, super_h, email)
    approve(client, super_h, req["id"], permissions)
    return headers, user_id, req["id"]


def notif_titles(user_id):
    from aegis.db import SessionLocal, SystemNotification

    db = SessionLocal()
    try:
        rows = (db.query(SystemNotification).filter_by(user_id=user_id)
                .order_by(SystemNotification.created_at.asc()).all())
        return [n.title for n in rows]
    finally:
        db.close()


def summary(client, super_h):
    r = client.get("/api/admin/developer-requests/summary", headers=super_h)
    assert r.status_code == 200, r.text
    return r.json()


# --------------------------------------------------------------------------- #
# A. registration — pending only, no self-grant, no role tampering
# --------------------------------------------------------------------------- #
def test_registration_pending_no_developer_access(client, super_h):
    email = uniq("reg")
    headers, user_id = register_developer(client, email, requested=["reviews.perform"])

    profile = me(client, headers)
    assert profile["role"] == "user"  # never granted at signup
    assert profile["developer_request_status"] == "pending"
    assert sorted(profile["permissions"]) == BASELINE

    own = own_request(client, headers)
    assert own["status"] == "pending"
    assert own["requested_permissions"] == ["reviews.perform"]
    assert sorted(own["effective_permissions"]) == BASELINE

    # restricted developer surfaces stay locked while pending
    assert client.get("/api/developer/review-queue", headers=headers).status_code == 403
    assert client.get("/api/developer/ai-support", headers=headers).status_code == 403

    assert "Developer request submitted" in notif_titles(user_id)


def test_registration_role_tampering_rejected(client):
    for role in ("admin", "super_admin", "support"):
        r = client.post("/api/auth/register", json={
            "email": uniq("tamper"), "full_name": "Tamper", "password": PW,
            "accept_terms": True, "role": role})
        assert r.status_code == 422, (role, r.text)


# --------------------------------------------------------------------------- #
# B/C/D/E. admin queue, counts, approval with a permission subset
# --------------------------------------------------------------------------- #
def test_summary_counts_reflect_workflow(client, super_h):
    before = summary(client, super_h)
    email = uniq("sum")
    register_developer(client, email)
    mid = summary(client, super_h)
    assert mid["pending_requests"] == before["pending_requests"] + 1

    req = find_request(client, super_h, email)
    approve(client, super_h, req["id"])
    after_approve = summary(client, super_h)
    assert after_approve["pending_requests"] == mid["pending_requests"] - 1
    assert after_approve["approved_developers"] == mid["approved_developers"] + 1
    assert after_approve["total_developers"] == mid["total_developers"] + 1

    email2 = uniq("sumrej")
    register_developer(client, email2)
    req2 = find_request(client, super_h, email2)
    r = client.post(f"/api/admin/developer-requests/{req2['id']}/reject",
                    headers=super_h, json={"note": "Not a fit"})
    assert r.status_code == 200, r.text
    after_reject = summary(client, super_h)
    assert after_reject["rejected_requests"] == before["rejected_requests"] + 1

    r = client.post(f"/api/admin/developer-requests/{req['id']}/suspend",
                    headers=super_h, json={"reason": "Audit"})
    assert r.status_code == 200, r.text
    final = summary(client, super_h)
    assert final["suspended_developers"] == after_reject["suspended_developers"] + 1
    assert final["approved_developers"] == after_reject["approved_developers"] - 1
    assert final["total_developers"] == after_reject["total_developers"]


def test_approve_with_subset_grants_only_selected(client, super_h):
    email = uniq("subset")
    headers, user_id = register_developer(client, email)
    req = find_request(client, super_h, email)

    detail = client.get(f"/api/admin/developer-requests/{req['id']}",
                        headers=super_h).json()
    assert detail["user"]["email"] == email
    assert detail["requested_permissions"] is None
    assert [h["action"] for h in detail["history"]] == ["submitted"]

    body = approve(client, super_h, req["id"],
                   permissions=["reviews.perform", "tickets.ai_support"])
    assert body["status"] == "approved"
    assert body["user_role"] == "developer"
    assert sorted(body["permissions"]) == ["reviews.perform", "tickets.ai_support"]

    profile = me(client, headers)
    assert profile["role"] == "developer"
    assert sorted(profile["permissions"]) == ["reviews.perform", "tickets.ai_support"]

    assert client.get("/api/developer/review-queue", headers=headers).status_code == 200
    assert client.get("/api/developer/ai-support", headers=headers).status_code == 200
    # not selected → denied server-side
    assert client.get("/api/developer/ai-diagnostics", headers=headers).status_code == 403

    assert "Developer access approved" in notif_titles(user_id)
    detail = client.get(f"/api/admin/developer-requests/{req['id']}",
                        headers=super_h).json()
    assert {h["action"] for h in detail["history"]} == {"submitted", "approved"}


def test_approve_defaults_and_unknown_permission(client, super_h):
    from aegis.db import DEVELOPER_PERMISSIONS

    email = uniq("defaults")
    headers, _ = register_developer(client, email)
    req = find_request(client, super_h, email)
    body = approve(client, super_h, req["id"])  # no permissions → defaults
    assert sorted(body["permissions"]) == sorted(DEVELOPER_PERMISSIONS)
    assert sorted(me(client, headers)["permissions"]) == sorted(DEVELOPER_PERMISSIONS)

    email2 = uniq("bogus")
    register_developer(client, email2)
    req2 = find_request(client, super_h, email2)
    r = client.post(f"/api/admin/developer-requests/{req2['id']}/approve",
                    headers=super_h, json={"permissions": ["bogus.perm"]})
    assert r.status_code == 422, r.text
    assert own_request(client, login(client, email2))["status"] == "pending"


def test_reject_reason_visible_and_resubmission_works(client, super_h):
    email = uniq("reject")
    headers, user_id = register_developer(client, email)
    req = find_request(client, super_h, email)
    r = client.post(f"/api/admin/developer-requests/{req['id']}/reject",
                    headers=super_h, json={"note": "Needs more security experience"})
    assert r.status_code == 200, r.text

    own = own_request(client, headers)
    assert own["status"] == "rejected"
    assert own["note"] == "Needs more security experience"
    assert own["can_resubmit"] is True
    assert "Developer request not approved" in notif_titles(user_id)

    r = client.post("/api/auth/developer-request/resubmit", headers=headers)
    assert r.status_code == 200, r.text
    assert own_request(client, headers)["status"] == "pending"

    approve(client, super_h, req["id"])
    assert me(client, headers)["role"] == "developer"


def test_requested_permissions_surfaced_to_admin(client, super_h):
    email = uniq("reqperms")
    register_developer(client, email, requested=["reviews.perform", "scans.read"])
    req = find_request(client, super_h, email)
    assert req["requested_permissions"] == ["reviews.perform", "scans.read"]
    detail = client.get(f"/api/admin/developer-requests/{req['id']}",
                        headers=super_h).json()
    assert detail["requested_permissions"] == ["reviews.perform", "scans.read"]


# --------------------------------------------------------------------------- #
# F/G/H/I/J. granular revoke, suspend, reactivate, full revoke + re-apply
# --------------------------------------------------------------------------- #
def test_granular_permissions_revoke_and_restore(client, super_h):
    headers, user_id, req_id = make_approved_developer(client, super_h, "granular")
    assert client.get("/api/developer/ai-support", headers=headers).status_code == 200

    r = client.post(f"/api/admin/developer-requests/{req_id}/permissions",
                    headers=super_h, json={"permissions": ["reviews.perform"]})
    assert r.status_code == 200, r.text
    assert sorted(r.json()["permissions"]) == ["reviews.perform"]
    assert client.get("/api/developer/ai-support", headers=headers).status_code == 403
    assert client.get("/api/developer/review-queue", headers=headers).status_code == 200
    assert "Developer permissions updated" in notif_titles(user_id)

    r = client.post(f"/api/admin/developer-requests/{req_id}/permissions",
                    headers=super_h, json={"permissions": []})
    assert r.status_code == 200, r.text
    assert client.get("/api/developer/review-queue", headers=headers).status_code == 403

    r = client.post(f"/api/admin/developer-requests/{req_id}/permissions",
                    headers=super_h,
                    json={"permissions": ["reviews.perform", "tickets.ai_support"]})
    assert r.status_code == 200, r.text
    assert client.get("/api/developer/ai-support", headers=headers).status_code == 200


def test_suspend_blocks_then_reactivate_restores(client, super_h):
    headers, user_id, req_id = make_approved_developer(client, super_h, "suspend")
    assert client.get("/api/developer/review-queue", headers=headers).status_code == 200

    r = client.post(f"/api/admin/developer-requests/{req_id}/suspend",
                    headers=super_h, json={"reason": "Under investigation"})
    assert r.status_code == 200, r.text
    assert r.json()["status"] == "suspended"

    profile = me(client, headers)  # still logged in, reduced to user baseline
    assert profile["role"] == "developer"
    assert sorted(profile["permissions"]) == BASELINE
    assert client.get("/api/developer/review-queue", headers=headers).status_code == 403
    assert client.get("/api/developer/ai-support", headers=headers).status_code == 403
    own = own_request(client, headers)
    assert own["status"] == "suspended" and own["note"] == "Under investigation"
    assert "Developer access suspended" in notif_titles(user_id)

    r = client.post(f"/api/admin/developer-requests/{req_id}/reactivate",
                    headers=super_h, json={})
    assert r.status_code == 200, r.text
    assert client.get("/api/developer/review-queue", headers=headers).status_code == 200
    assert "Developer access reactivated" in notif_titles(user_id)

    detail = client.get(f"/api/admin/developer-requests/{req_id}",
                        headers=super_h).json()
    actions = {h["action"] for h in detail["history"]}
    assert {"submitted", "approved", "suspended", "reactivated"} <= actions


def test_full_revoke_returns_to_user_and_reapply(client, super_h):
    headers, user_id, req_id = make_approved_developer(client, super_h, "revoke")
    r = client.post(f"/api/admin/developer-requests/{req_id}/revoke-permissions",
                    headers=super_h, json={"reason": "Role change"})
    assert r.status_code == 200, r.text
    assert r.json()["status"] == "revoked"

    profile = me(client, headers)
    assert profile["role"] == "user"
    assert sorted(profile["permissions"]) == BASELINE
    assert client.get("/api/developer/review-queue", headers=headers).status_code == 403
    assert "Developer access revoked" in notif_titles(user_id)

    r = client.post("/api/auth/developer-request", headers=headers, json={
        "headline": "Back again", "requested_permissions": ["reviews.perform"]})
    assert r.status_code == 200, r.text
    own = own_request(client, headers)
    assert own["status"] == "pending"
    assert own["requested_permissions"] == ["reviews.perform"]

    approve(client, super_h, req_id)
    assert me(client, headers)["role"] == "developer"


# --------------------------------------------------------------------------- #
# security boundaries
# --------------------------------------------------------------------------- #
def test_management_endpoints_require_super_admin(client, super_h):
    _, _, req_id = make_approved_developer(client, super_h, "guards")
    plain_h, _ = register_user(client, uniq("plain"))
    dev_h, _, _ = make_approved_developer(client, super_h, "guarddev")
    admin_h = create_staff(client, super_h, uniq("admin"), "admin")
    support_h = create_staff(client, super_h, uniq("support"), "support")

    calls = [
        ("get", "/api/admin/developer-requests", None),
        ("get", "/api/admin/developer-requests/summary", None),
        ("get", f"/api/admin/developer-requests/{req_id}", None),
        ("post", f"/api/admin/developer-requests/{req_id}/approve", {}),
        ("post", f"/api/admin/developer-requests/{req_id}/reject", {"note": "x"}),
        ("post", f"/api/admin/developer-requests/{req_id}/suspend", {}),
        ("post", f"/api/admin/developer-requests/{req_id}/reactivate", {}),
        ("post", f"/api/admin/developer-requests/{req_id}/permissions",
         {"permissions": []}),
        ("post", f"/api/admin/developer-requests/{req_id}/revoke-permissions", {}),
    ]
    for label, headers in (("user", plain_h), ("developer", dev_h),
                           ("admin", admin_h), ("support", support_h)):
        for method, path, body in calls:
            r = client.request(method, path, headers=headers, json=body)
            assert r.status_code == 403, (label, method, path, r.status_code, r.text)


def test_self_approval_blocked_and_super_admin_untouched(client, super_h):
    from aegis.db import DeveloperRequest, SessionLocal, User

    db = SessionLocal()
    try:
        root = db.query(User).filter_by(email=SUPER_EMAIL).first()
        assert root is not None and root.role.value == "super_admin"
        row = DeveloperRequest(user_id=root.id, status="pending")
        db.add(row)
        db.commit()
        req_id = row.id
        try:
            r = client.post(f"/api/admin/developer-requests/{req_id}/approve",
                            headers=super_h, json={})
            assert r.status_code == 403, r.text
            r = client.post(f"/api/admin/developer-requests/{req_id}/suspend",
                            headers=super_h, json={})
            assert r.status_code == 403, r.text
        finally:
            db.delete(db.get(DeveloperRequest, req_id))
            db.commit()
    finally:
        db.close()
    assert me(client, super_h)["role"] == "super_admin"


def test_cross_user_isolation(client, super_h):
    dev_h, dev_id, req_id = make_approved_developer(client, super_h, "crossA")
    other_h, _ = register_user(client, uniq("crossB"))

    # another (non-super) user cannot read the application or act on it
    assert client.get(f"/api/admin/developer-requests/{req_id}",
                      headers=other_h).status_code == 403
    assert client.post(f"/api/admin/developer-requests/{req_id}/approve",
                       headers=other_h, json={}).status_code == 403
    # the applicant cannot approve themselves either
    assert client.post(f"/api/admin/developer-requests/{req_id}/suspend",
                       headers=dev_h, json={}).status_code == 403
    # and each user only ever sees their own application status
    assert own_request(client, other_h)["status"] is None
    assert own_request(client, dev_h)["status"] == "approved"


def test_verdict_requires_active_reviews_permission(client, super_h):
    owner_h, _ = register_user(client, uniq("vowner"))
    dev_h, dev_id, req_id = make_approved_developer(client, super_h, "verdict")

    scan = client.post("/api/scans/snippet", headers=owner_h, json={
        "code": VULN, "filename": "run.py", "language": "python"})
    assert scan.status_code in (200, 201), scan.text
    findings = scan.json()["findings"]
    assert findings, "fixture must produce findings"
    finding_id = findings[0]["id"]

    review = client.post(f"/api/scans/{scan.json()['id']}/review-request",
                         headers=owner_h, json={"question": "Is this real?"})
    assert review.status_code == 201, review.text
    review_id = review.json()["id"]
    r = client.post(f"/api/reviews/{review_id}/assign", headers=super_h,
                    json={"developer_id": dev_id})
    assert r.status_code == 200, r.text

    verdict = {"verdict": "verified", "notes": "Confirmed: shell injection."}
    r = client.post(f"/api/reviews/{review_id}/findings/{finding_id}/verdict",
                    headers=dev_h, json=verdict)
    assert r.status_code == 200, r.text

    # revoke reviews.perform (keep a harmless permission) → verdicts denied
    r = client.post(f"/api/admin/developer-requests/{req_id}/permissions",
                    headers=super_h, json={"permissions": ["tickets.ai_support"]})
    assert r.status_code == 200, r.text
    r = client.post(f"/api/reviews/{review_id}/findings/{finding_id}/verdict",
                    headers=dev_h, json=verdict)
    assert r.status_code == 403, r.text

    # restore → verdicts work again, no re-registration needed
    r = client.post(f"/api/admin/developer-requests/{req_id}/permissions",
                    headers=super_h, json={"permissions": ["reviews.perform"]})
    assert r.status_code == 200, r.text
    r = client.post(f"/api/reviews/{review_id}/findings/{finding_id}/verdict",
                    headers=dev_h, json=verdict)
    assert r.status_code == 200, r.text


def test_suspended_developer_excluded_from_assignment(client, super_h):
    owner_h, _ = register_user(client, uniq("assignowner"))
    dev_h, dev_id, req_id = make_approved_developer(client, super_h, "suspended")

    scan = client.post("/api/scans/snippet", headers=owner_h, json={
        "code": VULN, "filename": "run.py", "language": "python"})
    assert scan.status_code in (200, 201), scan.text
    review = client.post(f"/api/scans/{scan.json()['id']}/review-request",
                         headers=owner_h, json={"question": "Check?"})
    assert review.status_code == 201, review.text
    review_id = review.json()["id"]

    options = client.get(f"/api/reviews/{review_id}/developers",
                         headers=super_h).json()
    assert any(o["id"] == dev_id for o in options)

    r = client.post(f"/api/admin/developer-requests/{req_id}/suspend",
                    headers=super_h, json={})
    assert r.status_code == 200, r.text

    options = client.get(f"/api/reviews/{review_id}/developers",
                         headers=super_h).json()
    assert all(o["id"] != dev_id for o in options)
    r = client.post(f"/api/reviews/{review_id}/assign", headers=super_h,
                    json={"developer_id": dev_id})
    assert r.status_code == 400, r.text
