"""Technical SEO guarantees: public pages indexable, private pages not.

These tests are the regression net for metadata (titles, descriptions,
canonicals, structured data), robots.txt / sitemap.xml validity, and the
noindex protection on the authenticated app and API docs.
"""

from __future__ import annotations

import json
import re
import xml.etree.ElementTree as ET

from fastapi.testclient import TestClient

from aegis.api.app import app

client = TestClient(app)

PUBLIC_PAGES = ["/", "/features", "/how-it-works", "/security-guide", "/about", "/contact", "/trust", "/documentation"]
PRIVATE_PREFIXES = ("/app", "/api/")
PRIVATE_EXACT = ("/docs", "/redoc", "/openapi.json")
ORIGIN = "https://aegisreview-ai.vercel.app"


# --------------------------------------------------------------------------- #
# public pages: indexable, unique, canonical
# --------------------------------------------------------------------------- #
def _head(path: str) -> str:
    r = client.get(path)
    assert r.status_code == 200, f"{path} -> {r.status_code}"
    return r.text.split("</head>")[0]


def test_public_pages_return_200():
    for p in PUBLIC_PAGES:
        assert client.get(p).status_code == 200, p


def test_unique_titles_and_descriptions():
    titles, descs = set(), set()
    for p in PUBLIC_PAGES:
        head = _head(p)
        t = re.search(r"<title>([^<]+)</title>", head)
        d = re.search(r'<meta name="description" content="([^"]+)"', head)
        assert t, f"{p}: missing title"
        assert d, f"{p}: missing description"
        assert "AegisReview" in t.group(1), f"{p}: title lacks brand"
        assert t.group(1) not in titles, f"duplicate title on {p}"
        assert d.group(1) not in descs, f"duplicate description on {p}"
        assert 30 <= len(t.group(1)) <= 70, f"{p}: title length {len(t.group(1))}"
        assert 80 <= len(d.group(1)) <= 170, f"{p}: desc length {len(d.group(1))}"
        titles.add(t.group(1))
        descs.add(d.group(1))


def test_canonical_tags_match_path():
    for p in PUBLIC_PAGES:
        head = _head(p)
        c = re.search(r'<link rel="canonical" href="([^"]+)"', head)
        assert c, f"{p}: missing canonical"
        expected = ORIGIN + "/" if p == "/" else ORIGIN + p
        assert c.group(1) == expected, f"{p}: canonical {c.group(1)} != {expected}"


def test_public_pages_are_indexable():
    for p in PUBLIC_PAGES:
        head = _head(p)
        robots = re.search(r'<meta name="robots" content="([^"]+)"', head)
        if robots:
            assert "noindex" not in robots.group(1), f"{p} must not be noindex"


def test_open_graph_and_twitter_on_every_public_page():
    for p in PUBLIC_PAGES:
        head = _head(p)
        for prop in ("og:title", "og:description", "og:url", "og:image",
                     "og:type", "og:site_name"):
            assert f'property="{prop}"' in head, f"{p}: missing {prop}"
        for name in ("twitter:card", "twitter:title", "twitter:description",
                     "twitter:image"):
            assert f'name="{name}"' in head, f"{p}: missing {name}"
        assert f'property="og:url" content="{ORIGIN}' in head


def test_single_h1_per_public_page():
    for p in PUBLIC_PAGES:
        r = client.get(p)
        h1s = re.findall(r"<h1[\s>]", r.text)
        assert len(h1s) == 1, f"{p}: {len(h1s)} h1 tags"


def test_landing_structured_data_parses():
    head = _head("/")
    blocks = re.findall(
        r'<script type="application/ld\+json">(.*?)</script>', head, re.S
    )
    assert blocks, "landing missing JSON-LD"
    data = json.loads(blocks[0])
    types = {node.get("@type") for node in data["@graph"]}
    assert {"Organization", "WebSite", "SoftwareApplication"} <= types
    app_node = next(n for n in data["@graph"] if n["@type"] == "SoftwareApplication")
    assert "aggregateRating" not in app_node, "no fake ratings allowed"
    assert "review" not in app_node, "no fake reviews allowed"


def test_subpages_have_breadcrumb_schema():
    for p in PUBLIC_PAGES[1:]:
        head = _head(p)
        blocks = re.findall(
            r'<script type="application/ld\+json">(.*?)</script>', head, re.S
        )
        assert blocks, f"{p}: missing JSON-LD"
        data = json.loads(blocks[0])
        assert data["@type"] == "BreadcrumbList", p
        items = data["itemListElement"]
        assert items[0]["item"] == ORIGIN + "/"
        assert items[-1]["item"].endswith(p)


# --------------------------------------------------------------------------- #
# robots.txt / sitemap.xml
# --------------------------------------------------------------------------- #
def test_robots_txt():
    r = client.get("/robots.txt")
    assert r.status_code == 200
    assert "text/plain" in r.headers["content-type"]
    body = r.text
    assert "User-agent: *" in body
    assert "Disallow: /app" in body
    assert "Disallow: /api/" in body
    assert "Allow: /api" in body
    assert f"Sitemap: {ORIGIN}/sitemap.xml" in body
    # essential public resources must NOT be blocked
    assert "Disallow: /static" not in body


def test_sitemap_xml_valid_and_public_only():
    r = client.get("/sitemap.xml")
    assert r.status_code == 200
    assert "xml" in r.headers["content-type"]
    root = ET.fromstring(r.text)  # raises if malformed
    ns = {"s": "http://www.sitemaps.org/schemas/sitemap/0.9"}
    locs = [el.text for el in root.findall("s:url/s:loc", ns)]
    assert len(locs) == len(set(locs)) == 11, locs
    for loc in locs:
        assert loc.startswith(ORIGIN + "/") or loc == ORIGIN, loc
        assert "/app" not in loc and "/docs" not in loc and "/api/" not in loc, loc
    assert ORIGIN + "/" in locs
    assert ORIGIN + "/api" in locs
    assert ORIGIN + "/trust" in locs
    assert ORIGIN + "/documentation" in locs
    assert ORIGIN + "/terms" in locs       # legal pages are public + indexable
    assert ORIGIN + "/privacy" in locs


def test_unknown_paths_404():
    for p in ("/definitely-not-a-page", "/features/extra", "/sitemap"):
        assert client.get(p).status_code == 404, p


# --------------------------------------------------------------------------- #
# private pages must never be indexable
# --------------------------------------------------------------------------- #
def test_private_pages_noindex():
    for p in ("/app", "/app/admin", "/app/overview", "/docs", "/redoc",
              "/openapi.json"):
        r = client.get(p)
        assert r.status_code == 200, p
        assert r.headers.get("X-Robots-Tag") == "noindex, nofollow", p


def test_app_shell_meta_noindex():
    r = client.get("/app")
    assert '<meta name="robots" content="noindex, nofollow">' in r.text


def test_no_private_urls_in_sitemap_or_robots_links():
    sitemap = client.get("/sitemap.xml").text
    robots = client.get("/robots.txt").text
    # no user data or session material anywhere near the public files
    for secret in ("demo@aegis", "aegis-demo", "aegis.tokens", "access_token"):
        assert secret not in sitemap
        assert secret not in robots
    # sitemap must not list private routes (robots.txt may *mention* them
    # as Disallow rules — that is its job)
    for private in ("/app", "/api/", "/docs", "reset=", "otc="):  # "/api/" = endpoints; the /api product page is public
        assert private not in sitemap, private


# --------------------------------------------------------------------------- #
# internal links resolve
# --------------------------------------------------------------------------- #
def test_internal_links_resolve():
    checked: dict[str, int] = {}
    for p in PUBLIC_PAGES:
        html = client.get(p).text
        for href in re.findall(r'href="(/[^"#]*)"', html):
            if href.startswith("/static/") or href.startswith("/api/"):
                continue
            if href not in checked:
                checked[href] = client.get(href).status_code
            assert checked[href] == 200, f"{p} -> {href} = {checked[href]}"
    # the crawler must have covered the new pages at minimum
    assert {"/features", "/how-it-works", "/security-guide", "/about",
            "/contact", "/app", "/docs"} <= set(checked)
