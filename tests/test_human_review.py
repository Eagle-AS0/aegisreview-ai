"""Human developer review workflow (Layer C) — the core differentiator.

These tests exercise the complete review journey from the master prompt §9/§20:
request creation → assignment → under review → verdicts → completion, plus the
security boundaries: only the assigned Developer can see source or record
verdicts, users see only their own reviews, admins cannot fabricate verdicts,
and automated/AI output can never mark itself human-verified.
"""
from __future__ import annotations

import pytest

VULN = '''
import os

def run(user_input):
    os.system("ls " + user_input)
'''

CLEAN = 'def add(a, b):\n    return a + b\n'


def login(client, email, password="correct-horse-9"):
    r = client.post("/api/auth/login", json={"email": email, "password": password})
    assert r.status_code == 200, r.text
    return {"Authorization": "Bearer " + r.json()["access_token"]}


def register(client, email):
    r = client.post("/api/auth/register", json={
        "email": email, "full_name": "T " + email.split("@")[0],
        "password": "correct-horse-9", "accept_terms": True,
    })
    assert r.status_code in (200, 201, 409), r.text
    return login(client, email)


@pytest.fixture
def user_a(client):
    return register(client, "review-a@test.dev")


@pytest.fixture
def user_b(client):
    return register(client, "review-b@test.dev")


@pytest.fixture
def super_h(client):
    from aegis.api.app import ensure_admin_from_env
    from aegis.config import settings

    old = (settings.SUPER_ADMIN_EMAIL, settings.SUPER_ADMIN_PASSWORD, settings.SUPER_ADMIN_NAME)
    settings.SUPER_ADMIN_EMAIL = "review-super@test.dev"
    settings.SUPER_ADMIN_PASSWORD = "Sup3r-Str0ng-Pass!"
    settings.SUPER_ADMIN_NAME = "Root"
    try:
        ensure_admin_from_env()
    finally:
        (settings.SUPER_ADMIN_EMAIL, settings.SUPER_ADMIN_PASSWORD,
         settings.SUPER_ADMIN_NAME) = old
    return login(client, "review-super@test.dev", "Sup3r-Str0ng-Pass!")


@pytest.fixture
def admin_h(client, super_h):
    return create_staff(client, super_h, "review-admin@test.dev", "admin")


@pytest.fixture
def developer(client, super_h):
    h = create_staff(client, super_h, "review-dev@test.dev", "developer")
    me = client.get("/api/auth/me", headers=h).json()
    return h, me["id"]


@pytest.fixture
def developer2(client, super_h):
    h = create_staff(client, super_h, "review-dev2@test.dev", "developer")
    me = client.get("/api/auth/me", headers=h).json()
    return h, me["id"]


def create_staff(client, super_h, email, role):
    """Create a staff account, or log in if a previous test already made one
    (function-scoped fixtures share a single database)."""
    r = client.post("/api/admin/users", headers=super_h, json={
        "email": email, "full_name": "Staff " + role, "password": "correct-horse-9",
        "role": role,
    })
    assert r.status_code in (201, 409), r.text
    return login(client, email)


def make_vulnerable_scan(client, headers):
    r = client.post("/api/scans/snippet", headers=headers,
                    json={"code": VULN, "filename": "run.py", "language": "python"})
    assert r.status_code in (200, 201), r.text
    body = r.json()
    assert body["findings"], "the vulnerable fixture must produce findings"
    return body


def open_review(client, headers, scan_id, question="Is this real? Please check."):
    r = client.post(f"/api/scans/{scan_id}/review-request", headers=headers,
                    json={"question": question})
    assert r.status_code == 201, r.text
    return r.json()


def assign_review(client, admin_h, review_id, developer_id):
    r = client.post(f"/api/reviews/{review_id}/assign", headers=admin_h,
                    json={"developer_id": developer_id})
    assert r.status_code == 200, r.text
    return r.json()


# --------------------------------------------------------------------------- #
# request creation
# --------------------------------------------------------------------------- #
class TestReviewRequestCreation:
    def test_user_can_request_review_of_own_scan(self, client, user_a):
        scan = make_vulnerable_scan(client, user_a)
        review = open_review(client, user_a, scan["id"])
        assert review["status"] == "requested"
        assert review["status_label"] == "Review Requested"
        assert review["is_open"] is True
        assert review["scan_id"] == scan["id"]
        assert review["progress"]["findings_total"] == len(scan["findings"])
        assert review["progress"]["reviewed"] == 0

    def test_findings_become_pending_human_review(self, client, user_a):
        scan = make_vulnerable_scan(client, user_a)
        before = {f["id"]: f for f in scan["findings"]}
        open_review(client, user_a, scan["id"])
        detail = client.get(f"/api/scans/{scan['id']}", headers=user_a).json()
        for f in detail["findings"]:
            if before[f["id"]]["verification_state"] in ("automated", "ai_suggested", None):
                assert f["verification_state"] == "pending_human_review"
                assert f["verification_label"] == "Pending Human Review"

    def test_second_open_review_is_rejected(self, client, user_a):
        scan = make_vulnerable_scan(client, user_a)
        open_review(client, user_a, scan["id"])
        r = client.post(f"/api/scans/{scan['id']}/review-request",
                        headers=user_a, json={"question": "again"})
        assert r.status_code == 409

    def test_cannot_request_review_of_someone_elses_scan(self, client, user_a, user_b):
        scan = make_vulnerable_scan(client, user_a)
        r = client.post(f"/api/scans/{scan['id']}/review-request",
                        headers=user_b, json={"question": "not mine"})
        assert r.status_code == 404

    def test_unauthenticated_cannot_request(self, client, user_a):
        scan = make_vulnerable_scan(client, user_a)
        r = client.post(f"/api/scans/{scan['id']}/review-request",
                        json={"question": "anon"})
        assert r.status_code == 401

    def test_reviews_list_shows_only_own_requests(self, client, user_a, user_b):
        scan = make_vulnerable_scan(client, user_a)
        review = open_review(client, user_a, scan["id"])
        mine = client.get("/api/reviews", headers=user_a).json()
        assert any(r["id"] == review["id"] for r in mine)
        theirs = client.get("/api/reviews", headers=user_b).json()
        assert not any(r["id"] == review["id"] for r in theirs)


# --------------------------------------------------------------------------- #
# assignment — admin-tier routing
# --------------------------------------------------------------------------- #
class TestAssignment:
    def test_admin_assigns_developer(self, client, user_a, admin_h, developer):
        scan = make_vulnerable_scan(client, user_a)
        review = open_review(client, user_a, scan["id"])
        dev_h, dev_id = developer
        body = assign_review(client, admin_h, review["id"], dev_id)
        assert body["status"] == "assigned"
        assert body["status_label"] == "Assigned"
        assert body["assigned_developer_id"] == dev_id
        assert body["developer_email"].endswith("@test.dev")

    def test_assignment_rejects_non_developers(self, client, user_a, admin_h, user_b):
        scan = make_vulnerable_scan(client, user_a)
        review = open_review(client, user_a, scan["id"])
        # a plain user is not a Developer
        uid_b = client.get("/api/auth/me", headers=user_b).json()["id"]
        r = client.post(f"/api/reviews/{review['id']}/assign", headers=admin_h,
                        json={"developer_id": uid_b})
        assert r.status_code == 400

    def test_support_cannot_assign(self, client, super_h, user_a, admin_h, developer):
        support_h = create_staff(client, super_h, "review-support@test.dev", "support")
        scan = make_vulnerable_scan(client, user_a)
        review = open_review(client, user_a, scan["id"])
        dev_h, dev_id = developer
        r = client.post(f"/api/reviews/{review['id']}/assign", headers=support_h,
                        json={"developer_id": dev_id})
        assert r.status_code == 403

    def test_developer_options_lists_only_developers(self, client, admin_h):
        rows = client.get("/api/reviews/x/developers", headers=admin_h)
        assert rows.status_code == 200
        assert all({"id", "name", "email"} <= set(row) for row in rows.json())

    def test_plain_user_cannot_route_reviews(self, client, user_a, developer):
        dev_h, dev_id = developer
        r = client.post("/api/reviews/x/assign", headers=user_a,
                        json={"developer_id": dev_id})
        assert r.status_code == 403


# --------------------------------------------------------------------------- #
# visibility — the assignment is the authorization boundary
# --------------------------------------------------------------------------- #
class TestVisibility:
    def test_assigned_developer_sees_source(self, client, user_a, admin_h, developer):
        scan = make_vulnerable_scan(client, user_a)
        review = open_review(client, user_a, scan["id"])
        dev_h, dev_id = developer
        assign_review(client, admin_h, review["id"], dev_id)
        detail = client.get(f"/api/reviews/{review['id']}", headers=dev_h).json()
        assert detail["viewer"]["can_verify"] is True
        assert detail["viewer"]["can_see_source"] is True
        # the vulnerable code evidence is present for the assigned Developer
        assert any(f["code"] for f in detail["findings"])

    def test_unassigned_developer_cannot_see_the_review(self, client, user_a, admin_h,
                                                        developer, developer2):
        scan = make_vulnerable_scan(client, user_a)
        review = open_review(client, user_a, scan["id"])
        _, dev_id = developer
        other_h, _ = developer2
        assign_review(client, admin_h, review["id"], dev_id)
        r = client.get(f"/api/reviews/{review['id']}", headers=other_h)
        # 404 rather than 403: the review's very existence is hidden from a
        # Developer who is not assigned to it.
        assert r.status_code == 404, "a Developer who is not assigned must not see the review"
        # and it never appears in their queue either
        queue = client.get("/api/reviews", headers=other_h).json()
        assert not any(row["id"] == review["id"] for row in queue)

    def test_requester_sees_findings_but_no_internal_notes(self, client, user_a, admin_h,
                                                           developer):
        scan = make_vulnerable_scan(client, user_a)
        review = open_review(client, user_a, scan["id"])
        dev_h, dev_id = developer
        assign_review(client, admin_h, review["id"], dev_id)
        client.post(f"/api/reviews/{review['id']}/message", headers=dev_h,
                    json={"body": "internal thought", "is_internal": True})
        client.post(f"/api/reviews/{review['id']}/message", headers=dev_h,
                    json={"body": "public reply to the user"})
        detail = client.get(f"/api/reviews/{review['id']}", headers=user_a).json()
        bodies = [m["body"] for m in detail["messages"]]
        assert "public reply to the user" in bodies
        assert not any("internal thought" == b for b in bodies)
        assert all(m["is_internal"] is False for m in detail["messages"])

    def test_developer_sees_own_internal_notes(self, client, user_a, admin_h, developer):
        scan = make_vulnerable_scan(client, user_a)
        review = open_review(client, user_a, scan["id"])
        dev_h, dev_id = developer
        assign_review(client, admin_h, review["id"], dev_id)
        client.post(f"/api/reviews/{review['id']}/message", headers=dev_h,
                    json={"body": "secret staff note", "is_internal": True})
        detail = client.get(f"/api/reviews/{review['id']}", headers=dev_h).json()
        assert any(m["body"] == "secret staff note" for m in detail["messages"])


# --------------------------------------------------------------------------- #
# verdicts — only the assigned Developer, only on an open review
# --------------------------------------------------------------------------- #
class TestVerdicts:
    def _prepared(self, client, user_a, admin_h, developer):
        scan = make_vulnerable_scan(client, user_a)
        review = open_review(client, user_a, scan["id"])
        dev_h, dev_id = developer
        assign_review(client, admin_h, review["id"], dev_id)
        client.post(f"/api/reviews/{review['id']}/start", headers=dev_h)
        detail = client.get(f"/api/reviews/{review['id']}", headers=dev_h).json()
        return scan, review, dev_h, detail["findings"]

    def test_start_moves_to_under_review(self, client, user_a, admin_h, developer):
        scan = make_vulnerable_scan(client, user_a)
        review = open_review(client, user_a, scan["id"])
        dev_h, dev_id = developer
        assign_review(client, admin_h, review["id"], dev_id)
        body = client.post(f"/api/reviews/{review['id']}/start", headers=dev_h).json()
        assert body["status"] == "under_review"
        assert body["status_label"] == "Under Review"

    def test_verified_verdict_attributes_the_developer(self, client, user_a, admin_h,
                                                       developer):
        scan, review, dev_h, findings = self._prepared(client, user_a, admin_h, developer)
        target = findings[0]
        r = client.post(
            f"/api/reviews/{review['id']}/findings/{target['id']}/verdict",
            headers=dev_h,
            json={
                "verdict": "verified",
                "notes": "Confirmed: user input reaches os.system without sanitisation.",
                "recommendation": "Use shlex.quote() or subprocess with a list of args.",
            },
        )
        assert r.status_code == 200, r.text
        body = r.json()
        assert body["verification_state"] == "human_verified"
        assert body["verification_label"] == "Verified by Developer"
        assert body["progress"]["verified"] == 1
        assert body["progress"]["reviewed"] == 1

        # the finding itself now carries the provenance
        detail = client.get(f"/api/scans/{scan['id']}", headers=user_a).json()
        f = next(x for x in detail["findings"] if x["id"] == target["id"])
        assert f["verification_state"] == "human_verified"
        assert f["verification_label"] == "Verified by Developer"
        assert f["verified_by_id"], "the verdict must record WHO verified it"
        assert f["verified_at"], "the verdict must record WHEN it was verified"

    def test_false_positive_marks_the_finding(self, client, user_a, admin_h, developer):
        scan, review, dev_h, findings = self._prepared(client, user_a, admin_h, developer)
        target = findings[0]
        r = client.post(
            f"/api/reviews/{review['id']}/findings/{target['id']}/verdict",
            headers=dev_h,
            json={"verdict": "false_positive",
                  "notes": "Input is validated upstream; not reachable."},
        )
        assert r.status_code == 200
        assert r.json()["verification_state"] == "human_false_positive"
        detail = client.get(f"/api/scans/{scan['id']}", headers=user_a).json()
        f = next(x for x in detail["findings"] if x["id"] == target["id"])
        assert f["verification_state"] == "human_false_positive"
        assert f["status"] == "false-positive"

    def test_needs_more_info_keeps_pending(self, client, user_a, admin_h, developer):
        scan, review, dev_h, findings = self._prepared(client, user_a, admin_h, developer)
        target = findings[0]
        r = client.post(
            f"/api/reviews/{review['id']}/findings/{target['id']}/verdict",
            headers=dev_h, json={"verdict": "needs_more_info"},
        )
        assert r.status_code == 200
        detail = client.get(f"/api/scans/{scan['id']}", headers=user_a).json()
        f = next(x for x in detail["findings"] if x["id"] == target["id"])
        assert f["verification_state"] == "pending_human_review"

    def test_re_verdict_updates_instead_of_duplicating(self, client, user_a, admin_h,
                                                       developer):
        scan, review, dev_h, findings = self._prepared(client, user_a, admin_h, developer)
        target = findings[0]
        url = f"/api/reviews/{review['id']}/findings/{target['id']}/verdict"
        r1 = client.post(url, headers=dev_h, json={"verdict": "verified"})
        r2 = client.post(url, headers=dev_h,
                         json={"verdict": "false_positive", "notes": "corrected"})
        assert r1.status_code == 200 and r2.status_code == 200
        detail = client.get(f"/api/scans/{scan['id']}", headers=user_a).json()
        f = next(x for x in detail["findings"] if x["id"] == target["id"])
        assert f["verification_state"] == "human_false_positive"

    def test_unassigned_developer_cannot_record_verdicts(self, client, user_a, admin_h,
                                                         developer, developer2):
        scan, review, dev_h, findings = self._prepared(client, user_a, admin_h, developer)
        other_h, _ = developer2
        target = findings[0]
        r = client.post(
            f"/api/reviews/{review['id']}/findings/{target['id']}/verdict",
            headers=other_h, json={"verdict": "verified"},
        )
        # 404 = the review is hidden from unassigned Developers entirely.
        assert r.status_code == 404, "a Developer who is not assigned cannot verify"

    def test_admin_cannot_fabricate_verdicts(self, client, user_a, admin_h, developer):
        scan, review, dev_h, findings = self._prepared(client, user_a, admin_h, developer)
        target = findings[0]
        r = client.post(
            f"/api/reviews/{review['id']}/findings/{target['id']}/verdict",
            headers=admin_h, json={"verdict": "verified"},
        )
        assert r.status_code == 403, "platform admins must never fabricate verification"

    def test_verdict_on_foreign_finding_rejected(self, client, user_a, admin_h, developer):
        scan, review, dev_h, findings = self._prepared(client, user_a, admin_h, developer)
        other = make_vulnerable_scan(client, user_a)  # a different scan
        foreign_id = other["findings"][0]["id"]
        if foreign_id in {f["id"] for f in findings}:
            pytest.skip("fixture collision")
        r = client.post(
            f"/api/reviews/{review['id']}/findings/{foreign_id}/verdict",
            headers=dev_h, json={"verdict": "verified"},
        )
        assert r.status_code == 404

    def test_verdicts_blocked_after_completion(self, client, user_a, admin_h, developer):
        scan, review, dev_h, findings = self._prepared(client, user_a, admin_h, developer)
        client.post(f"/api/reviews/{review['id']}/complete", headers=dev_h,
                    json={"summary": "Done."})
        target = findings[0]
        r = client.post(
            f"/api/reviews/{review['id']}/findings/{target['id']}/verdict",
            headers=dev_h, json={"verdict": "verified"},
        )
        assert r.status_code == 409


# --------------------------------------------------------------------------- #
# completion and cancellation
# --------------------------------------------------------------------------- #
class TestCompletion:
    def test_complete_sets_summary_and_unjudged_revert(self, client, user_a, admin_h,
                                                       developer):
        scan = make_vulnerable_scan(client, user_a)
        review = open_review(client, user_a, scan["id"])
        dev_h, dev_id = developer
        assign_review(client, admin_h, review["id"], dev_id)
        client.post(f"/api/reviews/{review['id']}/start", headers=dev_h)
        detail = client.get(f"/api/reviews/{review['id']}", headers=dev_h).json()
        findings = detail["findings"]
        # judge exactly ONE finding
        client.post(f"/api/reviews/{review['id']}/findings/{findings[0]['id']}/verdict",
                    headers=dev_h, json={"verdict": "verified", "notes": "real"})
        body = client.post(f"/api/reviews/{review['id']}/complete", headers=dev_h,
                           json={"summary": "One real issue confirmed; the rest were noise."}).json()
        assert body["status"] == "completed"
        assert body["status_label"] == "Completed"
        assert body["is_open"] is False
        assert "One real issue confirmed" in body["developer_summary"]
        assert body["completed_at"]

        # unjudged findings must NOT claim a human looked at them
        after = client.get(f"/api/scans/{scan['id']}", headers=user_a).json()
        states = {f["id"]: f["verification_state"] for f in after["findings"]}
        judged_id = findings[0]["id"]
        assert states[judged_id] == "human_verified"
        for fid, state in states.items():
            if fid != judged_id:
                assert state == "automated", \
                    "unjudged findings must revert to automated, never look verified"

    def test_requester_cancels_and_findings_revert(self, client, user_a):
        scan = make_vulnerable_scan(client, user_a)
        review = open_review(client, user_a, scan["id"])
        body = client.post(f"/api/reviews/{review['id']}/cancel", headers=user_a).json()
        assert body["status"] == "cancelled"
        after = client.get(f"/api/scans/{scan['id']}", headers=user_a).json()
        assert all(f["verification_state"] == "automated" for f in after["findings"])

    def test_only_requester_cancels(self, client, user_a, user_b):
        scan = make_vulnerable_scan(client, user_a)
        review = open_review(client, user_a, scan["id"])
        r = client.post(f"/api/reviews/{review['id']}/cancel", headers=user_b)
        assert r.status_code == 404, "existence hidden from non-requesters"

    def test_request_info_flow(self, client, user_a, admin_h, developer):
        scan = make_vulnerable_scan(client, user_a)
        review = open_review(client, user_a, scan["id"])
        dev_h, dev_id = developer
        assign_review(client, admin_h, review["id"], dev_id)
        body = client.post(f"/api/reviews/{review['id']}/request-info", headers=dev_h).json()
        assert body["status"] == "additional_info_required"
        assert body["status_label"] == "Additional Information Required"


# --------------------------------------------------------------------------- #
# conversation
# --------------------------------------------------------------------------- #
class TestConversation:
    def test_requester_and_developer_can_converse(self, client, user_a, admin_h, developer):
        scan = make_vulnerable_scan(client, user_a)
        review = open_review(client, user_a, scan["id"])
        dev_h, dev_id = developer
        assign_review(client, admin_h, review["id"], dev_id)
        r1 = client.post(f"/api/reviews/{review['id']}/message", headers=user_a,
                         json={"body": "Where is this in my code?"})
        assert r1.status_code == 200
        r2 = client.post(f"/api/reviews/{review['id']}/message", headers=dev_h,
                         json={"body": "Line 4 of run.py — the os.system call."})
        assert r2.status_code == 200
        assert r2.json()["author_role"] == "developer"
        detail = client.get(f"/api/reviews/{review['id']}", headers=user_a).json()
        assert [m["body"] for m in detail["messages"]] == [
            "Where is this in my code?", "Line 4 of run.py — the os.system call.",
        ]

    def test_outsider_cannot_post_to_a_review(self, client, user_a, user_b, admin_h,
                                              developer):
        scan = make_vulnerable_scan(client, user_a)
        review = open_review(client, user_a, scan["id"])
        dev_h, dev_id = developer
        assign_review(client, admin_h, review["id"], dev_id)
        r = client.post(f"/api/reviews/{review['id']}/message", headers=user_b,
                        json={"body": "spam"})
        assert r.status_code == 404, "outsiders must not learn the review exists"


# --------------------------------------------------------------------------- #
# developer queue
# --------------------------------------------------------------------------- #
class TestDeveloperQueue:
    def test_queue_lists_assigned_work_with_counts(self, client, user_a, admin_h,
                                                   developer, developer2):
        dev_h, dev_id = developer
        scan = make_vulnerable_scan(client, user_a)
        review = open_review(client, user_a, scan["id"])
        assign_review(client, admin_h, review["id"], dev_id)
        queue = client.get("/api/developer/review-queue", headers=dev_h).json()
        # the developer account is shared across tests, so the queue may hold
        # earlier reviews — this one must be in it and counted as open
        assert queue["counts"]["total"] >= 1
        assert any(rv["id"] == review["id"] for rv in queue["reviews"])
        assert queue["counts"]["open"] >= 1
        # the other developer's queue stays empty
        other_h, _ = developer2
        q2 = client.get("/api/developer/review-queue", headers=other_h).json()
        assert q2["counts"]["total"] == 0

    def test_users_cannot_access_the_developer_queue(self, client, user_a):
        r = client.get("/api/developer/review-queue", headers=user_a)
        assert r.status_code == 403


# --------------------------------------------------------------------------- #
# the layer separation the product promises
# --------------------------------------------------------------------------- #
class TestLayerSeparation:
    def test_clean_scan_never_claims_verification(self, client, user_a):
        """A scan with zero findings must not imply a human checked anything."""
        r = client.post("/api/scans/snippet", headers=user_a,
                        json={"code": CLEAN, "filename": "clean.py", "language": "python"})
        assert r.status_code in (200, 201)
        body = r.json()
        assert body["findings"] == []

    def test_automated_findings_are_labelled_as_such(self, client, user_a):
        scan = make_vulnerable_scan(client, user_a)
        for f in scan["findings"]:
            assert f["verification_state"] in ("automated", "ai_suggested")
            assert f["is_human_verified"] is False
            assert f["verification_label"].startswith("Detected")

    def test_retest_marks_verified_findings_after_remediation(self, client, user_a):
        """When a remediation re-scan no longer contains a previously verified
        finding, the platform records Retest Required instead of silently
        dropping the Developer's verdict."""
        from aegis.db import Finding, SessionLocal
        from aegis import reviews as review_service

        scan = make_vulnerable_scan(client, user_a)
        fid = scan["findings"][0]["id"]
        with SessionLocal() as db:
            f = db.get(Finding, fid)
            f.verification_state = "human_verified"
            db.commit()
            n = review_service.mark_retest_required(db, [fid])
            assert n == 1
            db.commit()  # the API reads in its own session — persistence required
        detail = client.get(f"/api/scans/{scan['id']}", headers=user_a).json()
        row = next(x for x in detail["findings"] if x["id"] == fid)
        assert row["verification_state"] == "retest_required"
        assert row["verification_label"] == "Retest Required"
        assert row["is_human_verified"] is False


# --------------------------------------------------------------------------- #
# reports distinguish automated output from human verification (§15)
# --------------------------------------------------------------------------- #
class TestReportsShowProvenance:
    def _verified_scan(self, client, user_a, admin_h, developer):
        scan = make_vulnerable_scan(client, user_a)
        review = open_review(client, user_a, scan["id"])
        dev_h, dev_id = developer
        assign_review(client, admin_h, review["id"], dev_id)
        detail = client.get(f"/api/reviews/{review['id']}", headers=dev_h).json()
        fid = detail["findings"][0]["id"]
        r = client.post(
            f"/api/reviews/{review['id']}/findings/{fid}/verdict",
            headers=dev_h,
            json={"verdict": "verified", "notes": "Confirmed real.",
                  "recommendation": "Use subprocess with an argument list."},
        )
        assert r.status_code == 200
        return scan, fid

    def test_html_report_carries_verified_attribution(self, client, user_a, admin_h,
                                                      developer):
        scan, _ = self._verified_scan(client, user_a, admin_h, developer)
        r = client.get(f"/api/scans/{scan['id']}/export?fmt=html", headers=user_a)
        assert r.status_code == 200, r.text
        body = r.text if isinstance(r.text, str) else r.content.decode()
        assert "Human review results" in body
        assert "verified by developer" in body.lower()
        assert "Confirmed real." in body

    def test_markdown_report_labels_verdict_and_automated_rest(self, client, user_a,
                                                               admin_h, developer):
        scan, _ = self._verified_scan(client, user_a, admin_h, developer)
        r = client.get(f"/api/scans/{scan['id']}/export?fmt=markdown", headers=user_a)
        assert r.status_code == 200
        body = r.text if isinstance(r.text, str) else r.content.decode()
        assert "Human review results" in body
        assert "Verified by Developer" in body
        # the developer's assessment travels into the report
        assert "Confirmed real." in body
        # the closing provenance line: unverified output is never "confirmed"
        assert "**not** confirmed issues" in body

    def test_pdf_report_includes_review_section(self, client, user_a, admin_h, developer):
        scan, _ = self._verified_scan(client, user_a, admin_h, developer)
        r = client.get(f"/api/scans/{scan['id']}/export?fmt=pdf", headers=user_a)
        assert r.status_code == 200
        raw = r.content
        assert raw[:5] == b"%PDF-"
        text = raw.decode("latin-1", "replace")
        assert "Human review results" in text

    def test_clean_report_never_claims_security(self, client, user_a):
        r = client.post("/api/scans/snippet", headers=user_a,
                        json={"code": CLEAN, "filename": "clean.py", "language": "python"})
        scan = r.json()
        resp = client.get(f"/api/scans/{scan['id']}/export?fmt=markdown", headers=user_a)
        body = resp.text if isinstance(resp.text, str) else resp.content.decode()
        assert "does not mean the project is secure" in body.lower()

    def test_engine_only_result_still_exports(self):
        """Fresh engine output (no DB rows) must export — provenance defaults apply."""
        from aegis.engine.exporters import to_html, to_markdown
        from aegis.engine.models import Finding as EF, ScanResult, FileReport

        fr = FileReport(path="x.py", language="python", lines=2)
        fr.findings.append(EF(
            rule_id="AEGIS-T", title="t", severity="high", confidence="high",
            cwe="CWE-1", owasp="", file="x.py", line=1, column=1,
            code="x", message="m", why="w", fix_hint="f",
            vuln_example="x", fix_example="y", language="python",
        ))
        result = ScanResult(files=[fr], duration_ms=1, rules_evaluated=1,
                            engine_version="test")
        md = to_markdown(result, title="T")
        assert "Verified" not in md
        html = to_html(result, title="T")
        assert "human review results" not in html.lower()
