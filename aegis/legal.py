"""Legal document versions — single source of truth.

The consent endpoints and the legal pages both read these, so a version
bump (material change) updates the whole chain together. When a document
is materially updated: bump the version here, update the HTML page, and
clients with an older accepted version will report `accepted: false` from
GET /api/auth/consent so the UI can request renewed consent (renewals are
recorded with consent_method="renewal").
"""

TERMS_VERSION = "1.0"
PRIVACY_VERSION = "1.0"
LEGAL_LAST_UPDATED = "2026-12-27"
