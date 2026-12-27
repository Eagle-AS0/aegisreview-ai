"""Legal pages structure: TOC integrity, no duplication, cross-links.

Regression coverage for the 2026-12-27 legal review:
- the Terms TOC previously rendered raw Python tuple reprs containing the
  full section HTML (unreadable TOC + every section duplicated in the DOM);
- bracketed placeholders ("[contact email — owner to provide]" etc.) must
  never ship — missing operator details belong in the visible owner
  configuration checklist;
- Terms and Privacy must cross-link, and both must be reachable from the
  landing footer and the sitemap.
"""

from __future__ import annotations

import re


def _toc_segment(html: str) -> str:
    start = html.index('<nav class="legal-toc"')
    end = html.index("</nav>", start)
    return html[start:end]


def _assert_structure(client, path: str):
    r = client.get(path)
    assert r.status_code == 200, path
    html = r.text

    toc = _toc_segment(html)
    toc_links = re.findall(r'href="#(s\d+)">([^<]+)</a>', toc)
    headings = re.findall(r'<h2 id="(s\d+)">\s*\d+\.\s*([^<]+)</h2>', html)

    # TOC lists exactly the sections, in order, by their real titles
    assert toc_links, f"{path}: empty TOC"
    assert [i for i, _ in toc_links] == [i for i, _ in headings]
    assert [t.strip() for _, t in toc_links] == [t.strip() for _, t in headings]

    # no tuple reprs / leaked section HTML inside the TOC
    assert "('" not in toc and "<p>" not in toc and "<ul>" not in toc

    # every section id exists exactly once (no duplicated sections)
    for sid, _title in headings:
        assert html.count(f'id="{sid}"') == 1, f"{path}: duplicate id {sid}"

    # no unresolved placeholders anywhere on the page
    for token in ("[contact email", "[legal entity", "[retention period",
                  "[SLA", "[business address", "[or zero if", "owner to provide"):
        assert token not in html, f"{path}: placeholder remains: {token}"
    assert "owner configuration checklist" in html.lower()
    return html


def test_terms_structure(client):
    html = _assert_structure(client, "/terms")
    # body copy appears once (previously duplicated inside the broken TOC)
    assert html.count("Creating an AegisReview AI account requires your explicit acceptance") == 1
    assert html.count("The scanner applies a fixed set of deterministic rules") == 1
    # cross-link to Privacy
    assert 'href="/privacy"' in html
    # verified-claims wording (see docs/LEGAL_REVIEW_REPORT.md)
    assert "flagged line of code" in html
    assert "refuses to store keys" in html


def test_privacy_structure(client):
    html = _assert_structure(client, "/privacy")
    assert html.count("This policy explains what AegisReview AI collects") == 1
    # cross-link back to Terms
    assert 'href="/terms"' in html
    # verified-claims wording
    assert "USER_KEY_ENCRYPTION_KEY" in html
    assert "flagged line of code itself (truncated)" in html
    assert "refuses to store keys" in html


def test_legal_pages_in_sitemap_and_landing_footer(client):
    sm = client.get("/sitemap.xml")
    assert sm.status_code == 200
    assert "https://aegisreview-ai.vercel.app/terms" in sm.text
    assert "https://aegisreview-ai.vercel.app/privacy" in sm.text

    landing = client.get("/")
    assert landing.status_code == 200
    assert 'href="/terms"' in landing.text
    assert 'href="/privacy"' in landing.text


def test_legal_anchor_targets_exist(client):
    """Every TOC href must resolve to a real section id (direct-link safe)."""
    for path in ("/terms", "/privacy"):
        html = client.get(path).text
        for sid in re.findall(r'href="#(s\d+)"', _toc_segment(html)):
            assert f'id="{sid}"' in html
