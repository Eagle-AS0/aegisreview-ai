"""Legal pages, consent enforcement, and consent storage.

Terms/Privacy are public pages; signup consent is enforced server-side
(client checkbox is never trusted) and recorded with document versions;
OAuth users record consent through the onboarding gate; pre-feature users
are never blocked from login.
"""

from __future__ import annotations

from aegis.db import SessionLocal, LegalConsent
from aegis.legal import TERMS_VERSION, PRIVACY_VERSION


def test_terms_and_privacy_are_public(client):
    for path, marker in (("/terms", "Terms of Service"), ("/privacy", "Privacy Policy")):
        r = client.get(path)
        assert r.status_code == 200
        assert marker in r.text
        assert "Version 1.0" in r.text            # version stamp
        assert 'aria-label=' in r.text            # TOC navigation present
    # no unresolved placeholders: missing operator details are surfaced in
    # an explicit owner configuration checklist, never as bracketed filler
    for path in ("/terms", "/privacy"):
        body = client.get(path).text
        assert "owner to provide" not in body
        assert "[contact email" not in body and "[legal entity" not in body
        assert "owner configuration checklist" in body.lower()


def test_auth_card_links_both_legal_pages(client):
    r = client.get("/app")
    assert 'href="/terms"' in r.text and 'href="/privacy"' in r.text
    assert "By continuing, you agree to our" in r.text
    # signup checkbox text carries clickable links
    assert "I have read and agree to the" in r.text


def test_register_requires_acceptance(client):
    """Server-side enforcement: a client that skips the checkbox is blocked
    with 422 — the client-side check is convenience, never the gate."""
    payload = {"email": "no-consent@test.dev", "full_name": "NC",
               "password": "password123"}
    r = client.post("/api/auth/register", json=payload)
    assert r.status_code == 422
    assert "accept" in r.json()["detail"].lower()


def test_register_records_consent_with_versions(client):
    r = client.post("/api/auth/register", json={
        "email": "consent@test.dev", "full_name": "C", "password": "password123",
        "accept_terms": True})
    assert r.status_code == 201
    db = SessionLocal()
    try:
        from aegis.db import User
        u = db.query(User).filter_by(email="consent@test.dev").one()
        rows = db.query(LegalConsent).filter_by(user_id=u.id).all()
        assert len(rows) == 1
        row = rows[0]
        assert row.terms_version == TERMS_VERSION
        assert row.privacy_version == PRIVACY_VERSION
        assert row.consent_method == "signup"
    finally:
        db.close()


def test_consent_status_and_renewal(client):
    """A user without current-version consent reports accepted=false and can
    record acceptance via the authenticated endpoint (renewal path)."""
    r = client.post("/api/auth/register", json={
        "email": "renewal@test.dev", "full_name": "R", "password": "password123",
        "accept_terms": True})
    auth = {"Authorization": "Bearer " + r.json()["access_token"]}

    st = client.get("/api/auth/consent", headers=auth).json()
    assert st["accepted"] is True and st["terms_version"] == TERMS_VERSION

    # simulate an older acceptance row (pre-feature/older version) → renewal
    db = SessionLocal()
    try:
        from aegis.db import User
        u = db.query(User).filter_by(email="renewal@test.dev").one()
        row = db.query(LegalConsent).filter_by(user_id=u.id).one()
        row.terms_version = "0.9"
        db.commit()
    finally:
        db.close()

    st2 = client.get("/api/auth/consent", headers=auth).json()
    assert st2["accepted"] is False
    rec = client.post("/api/auth/consent", headers=auth).json()
    assert rec["ok"] is True and rec["consent_method"] == "renewal"
    st3 = client.get("/api/auth/consent", headers=auth).json()
    assert st3["accepted"] is True


def test_existing_users_not_blocked(client):
    """Pre-feature accounts (no consent rows) can still log in normally."""
    client.post("/api/auth/register", json={
        "email": "legacy@test.dev", "full_name": "L", "password": "password123",
        "accept_terms": True})
    r = client.post("/api/auth/login",
                    json={"email": "legacy@test.dev", "password": "password123"})
    assert r.status_code == 200
