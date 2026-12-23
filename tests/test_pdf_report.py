"""PDF report export: real bytes, correct media type, wired through the API."""

from __future__ import annotations

import pytest

VULN = 'import pickle\nfrom flask import request\n\ndef load():\n    return pickle.loads(request.data)\n'


def test_pdf_exporter_emits_valid_document():
    from aegis.engine.analyzer import analyze_source
    from aegis.engine.exporters import export
    from aegis.engine.models import ScanResult

    result = ScanResult(files=[analyze_source(VULN, "app.py")])
    content, media = export(result, "pdf", title="AegisReview - app.py")
    assert media == "application/pdf"
    assert isinstance(content, bytes)
    assert content.startswith(b"%PDF-")
    assert content.rstrip().endswith(b"%%EOF")
    assert b"Score" in content
    assert b"startxref" in content


def test_pdf_report_via_api(auth, client):
    r = client.post("/api/scans/snippet", json={"code": VULN, "filename": "app.py"}, headers=auth)
    assert r.status_code == 200, r.text
    scan_id = r.json()["id"]

    r = client.post(f"/api/scans/{scan_id}/reports", json={"format": "pdf"}, headers=auth)
    assert r.status_code == 200, r.text
    assert r.headers["content-type"].startswith("application/pdf")
    assert r.headers["content-disposition"].endswith('.pdf"')
    assert r.content.startswith(b"%PDF-")

    # history records the pdf format and can be re-downloaded
    r = client.get("/api/reports", headers=auth)
    pdf_reports = [x for x in r.json() if x["format"] == "pdf"]
    assert pdf_reports, r.text
    r = client.get(f"/api/reports/{pdf_reports[0]['id']}", headers=auth)
    assert r.status_code == 200
    assert r.content.startswith(b"%PDF-")

    # direct export endpoint agrees
    r = client.get(f"/api/scans/{scan_id}/export?fmt=pdf", headers=auth)
    assert r.status_code == 200
    assert r.content.startswith(b"%PDF-")
