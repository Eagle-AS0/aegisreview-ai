"""Report exporters: SARIF 2.1.0, Markdown, self-contained HTML, PDF."""

from __future__ import annotations

import html
import json
import re
from datetime import datetime, timezone
from typing import Any

from .models import SEVERITIES, ScanResult
from .rules import RULES

SARIF_LEVEL = {
    "critical": "error",
    "high": "error",
    "medium": "warning",
    "low": "note",
    "info": "note",
}
SARIF_SECURITY_SEVERITY = {
    "critical": "9.5",
    "high": "8.0",
    "medium": "5.5",
    "low": "3.0",
    "info": "0.0",
}
_SEV_COLOR = {
    "critical": "#b91c1c",
    "high": "#ea580c",
    "medium": "#ca8a04",
    "low": "#2563eb",
    "info": "#64748b",
}


def to_sarif(result: ScanResult, tool_uri: str = "https://github.com/Panelv4/aegisreview-ai-v2") -> dict[str, Any]:
    """SARIF 2.1.0 — uploads directly to GitHub code scanning."""
    rules_meta = []
    for rule in RULES:
        rules_meta.append(
            {
                "id": rule.id,
                "name": rule.title.replace(" ", ""),
                "shortDescription": {"text": rule.title},
                "fullDescription": {"text": rule.why},
                "help": {
                    "text": rule.fix_hint,
                    "markdown": f"**Why**\n\n{rule.why}\n\n**Fix**\n\n```\n{rule.fix_example}\n```",
                },
                "defaultConfiguration": {"level": SARIF_LEVEL[rule.severity]},
                "properties": {
                    "tags": list(rule.tags) + ["security"],
                    "cwe": rule.cwe,
                    "owasp": rule.owasp,
                    "security-severity": SARIF_SECURITY_SEVERITY[rule.severity],
                    "precision": rule.confidence,
                },
                "helpUri": (rule.references[0] if rule.references else tool_uri),
            }
        )

    results = []
    for f in result.findings:
        results.append(
            {
                "ruleId": f.rule_id,
                "level": SARIF_LEVEL[f.severity],
                "message": {"text": f"{f.title}: {f.message}"},
                "locations": [
                    {
                        "physicalLocation": {
                            "artifactLocation": {"uri": f.file, "uriBaseId": "%SRCROOT%"},
                            "region": {
                                "startLine": max(1, f.line),
                                "startColumn": max(1, f.column),
                            },
                        },
                        "logicalLocations": [{"fullyQualifiedName": f"{f.file}:{f.line}"}],
                    }
                ],
                "partialFingerprints": {"aegis/v1": f.fingerprint},
                "properties": {
                    "severity": f.severity,
                    "confidence": f.confidence,
                    "cwe": f.cwe,
                    "owasp": f.owasp,
                    "snippet": f.code,
                },
            }
        )

    return {
        "$schema": "https://json.schemastore.org/sarif-2.1.0.json",
        "version": "2.1.0",
        "runs": [
            {
                "tool": {
                    "driver": {
                        "name": "AegisReview",
                        "version": result.engine_version,
                        "informationUri": tool_uri,
                        "rules": rules_meta,
                    }
                },
                "results": results,
                "invocations": [
                    {
                        "executionSuccessful": True,
                        "endTimeUtc": datetime.now(timezone.utc).isoformat(),
                    }
                ],
                "properties": {
                    "score": result.score,
                    "grade": result.grade,
                    "verdict": result.verdict,
                    "counts": result.counts,
                },
            }
        ],
    }


VERIFICATION_LABELS = {
    "automated": "Detected (automated)",
    "ai_suggested": "AI Suggested (unverified)",
    "pending_human_review": "Pending Human Review",
    "human_verified": "Verified by Developer",
    "human_false_positive": "False Positive (confirmed by Developer)",
    "retest_required": "Retest Required",
}


def _verif(f) -> tuple[str, str]:
    """(label, reviewer) provenance for one finding."""
    state = getattr(f, "verification_state", "") or "automated"
    return VERIFICATION_LABELS.get(state, state.replace("_", " ").title()), getattr(f, "verified_by_name", "") or ""


def human_review_section(result: ScanResult) -> list[str]:
    """Report section distinguishing automated results from human verdicts.

    Required wording: automated findings are clearly separated from
    developer-verified ones, and a clean scan never claims the project is
    secure. Returns markdown lines; the HTML exporter wraps them itself.
    """
    verified = [f for f in result.findings if (getattr(f, "verification_state", "") or "") == "human_verified"]
    fps = [f for f in result.findings if (getattr(f, "verification_state", "") or "") == "human_false_positive"]
    retest = [f for f in result.findings if (getattr(f, "verification_state", "") or "") == "retest_required"]
    pending = [f for f in result.findings if (getattr(f, "verification_state", "") or "").startswith(("pending", "ai_suggested"))]
    if not (verified or fps or retest):
        return []
    out = ["## Human review results", "",
           "A real developer examined part of this scan. Their verdicts are recorded",
           "below with attribution; everything else remains automated output.", ""]
    for f in verified:
        who, at = _verif(f)[1], getattr(f, "verified_at", "") or ""
        out.append(f"- **Verified** by {who or 'a developer'}{(' on ' + at[:10]) if at else ''}: "
                   f"`{f.severity.upper()}` {f.title} (`{f.file}:{f.line}`)")
        _notes = (getattr(f, 'review_notes', '') or '').strip()
        if _notes:
            out.append(f'  - Developer assessment: {_notes}')
    for f in fps:
        out.append(f"- **False positive** (developer-confirmed): {f.title} (`{f.file}:{f.line}`)")
    for f in retest:
        out.append(f"- **Retest required**: {f.title} (`{f.file}:{f.line}`) — previously verified; confirm the fix removed it")
    if pending:
        out.append(f"- {len(pending)} finding(s) remain automated / pending human review — no developer verdict exists for them")
    out += ["", "Automated findings without a developer verdict are **not** confirmed issues;", ""]
    return out


def to_markdown(result: ScanResult, title: str = "Security Review") -> str:
    c = result.counts
    lines = [
        f"# {title}",
        "",
        f"**Score** {result.score}/100 (grade {result.grade}) · **Verdict:** {result.verdict}",
        "",
        f"`{c['critical']} critical` · `{c['high']} high` · `{c['medium']} medium` · "
        f"`{c['low']} low` · {result.total_lines} lines in {len(result.scannable_files)} files "
        f"· {result.duration_ms} ms",
        "",
    ]
    if result.findings:
        lines += ["## Findings", ""]
        for f in sorted(
            result.findings,
            key=lambda x: (SEVERITIES.index(x.severity), x.file, x.line),
        ):
            vlabel, who = _verif(f)
            tag = f" — {vlabel}" + (f" by {who}" if who and vlabel == VERIFICATION_LABELS["human_verified"] else "")
            lines += [
                f"### {f.severity.upper()} · {f.title}{tag}",
                f"`{f.file}:{f.line}` · {f.rule_id} · {f.cwe} · {f.owasp}",
                "",
                "```",
                f.code,
                "```",
                "",
                f"**Why it matters** — {f.why}",
                "",
                f"**Fix** — {f.fix_hint}",
                "",
                "```diff",
                *[f"- {ln}" for ln in f.vuln_example.splitlines()],
                *[f"+ {ln}" for ln in f.fix_example.splitlines()],
                "```",
                "",
            ]
    else:
        lines += [
            "No findings.",
            "",
            "**This does not mean the project is secure** — it means no rule in this",
            "engine matched the scanned code. Automated analysis has blind spots.",
            "",
        ]
    lines += human_review_section(result)
    lines += [
        "---",
        f"Generated by AegisReview {result.engine_version} · "
        f"{datetime.now(timezone.utc).strftime('%Y-%m-%d %H:%M UTC')}",
    ]
    return "\n".join(lines)


_INLINE_CODE = re.compile(r"`([^`]{1,120})`")


def _rich(text: str) -> str:
    """Escape, then re-introduce `code` spans. Never trusts rule text as markup."""
    return _INLINE_CODE.sub(r"<code>\1</code>", html.escape(text))


def to_html(result: ScanResult, title: str = "Security Review") -> str:
    """Self-contained (no external CSS/JS) HTML report — safe to email or archive."""
    e = html.escape
    c = result.counts
    chips = "".join(
        f'<span class="chip" style="--c:{_SEV_COLOR[s]}">{c[s]} {s}</span>' for s in SEVERITIES
    )

    # human-review provenance for the HTML report
    vrows = []
    for f in sorted(result.findings, key=lambda x: (SEVERITIES.index(x.severity), x.file, x.line)):
        state = getattr(f, "verification_state", "") or "automated"
        if state in ("human_verified", "human_false_positive", "retest_required"):
            label = VERIFICATION_LABELS[state]
            who = getattr(f, "verified_by_name", "") or ""
            note = getattr(f, "review_notes", "") or ""
            vrows.append(
                f'<li><strong>{e(label)}</strong>'
                + (f' by {e(who)}' if who and state == "human_verified" else '')
                + f' &mdash; <span class="loc">{e(f.file)}:{f.line}</span> {e(f.title)}'
                + (f'<br><em>{e(note)}</em>' if note else '') + '</li>'
            )
    n_auto = sum(1 for f in result.findings
                 if (getattr(f, "verification_state", "") or "automated") not in
                 ("human_verified", "human_false_positive", "retest_required"))
    review_html = ""
    if vrows:
        pending_note = (f'<p class="review-note">{n_auto} finding(s) remain automated '
                        'output &mdash; no developer verdict exists for them.</p>'
                        if n_auto else '')
        review_html = ('<section class="review"><h2>Human review results</h2>'
                       '<p class="review-note">A real developer examined part of this scan. '
                       'Their verdicts are recorded below with attribution; everything else '
                       'remains automated output.</p><ul>' + ''.join(vrows) + '</ul>'
                       + pending_note + '</section>')

    rows = []
    for f in sorted(result.findings, key=lambda x: (SEVERITIES.index(x.severity), x.file, x.line)):
        vlabel, who = _verif(f)
        vbadges = {
            "human_verified": '<span class="vbadge ok">verified by developer</span>',
            "human_false_positive": '<span class="vbadge">false positive &mdash; confirmed by developer</span>',
            "retest_required": '<span class="vbadge warn">retest required</span>',
            "pending_human_review": '<span class="vbadge">pending human review</span>',
            "ai_suggested": '<span class="vbadge">AI suggested &mdash; unverified</span>',
        }
        vhtml = vbadges.get(vlabel, '')
        trace = ""
        if len(f.evidence) > 1:
            src = f.evidence[0]
            trace = (
                '<div class="trace"><span class="tag src">source</span> '
                f"<code>{e(src.code)}</code> <span class=\"arrow\">&#8594;</span> "
                f'<span class="tag sink">sink</span> line {f.line}</div>'
            )
        rows.append(
            f"""<details class="finding sev-{f.severity}">
  <summary>
    <span class="sev">{f.severity}</span>
    <span class="ftitle">{e(f.title)}{vhtml}</span>
    <span class="loc">{e(f.file)}:{f.line}</span>
  </summary>
  <div class="body">
    <div class="meta">{f.rule_id} · {f.cwe} · {e(f.owasp)} · confidence {f.confidence}</div>
    <pre class="code">{e(f.code)}</pre>
    {trace}
    <h4>Why it matters</h4><p>{_rich(f.why)}</p>
    <h4>Fix</h4><p>{_rich(f.fix_hint)}</p>
    <div class="diff">
      <pre class="bad">{e(f.vuln_example)}</pre>
      <pre class="good">{e(f.fix_example)}</pre>
    </div>
  </div>
</details>"""
        )

    return f"""<!DOCTYPE html>
<html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>{e(title)}</title>
<style>
  :root {{ color-scheme: light dark; }}
  * {{ box-sizing: border-box; }}
  body {{ margin:0; padding:32px; font:15px/1.6 -apple-system,BlinkMacSystemFont,"Segoe UI",Inter,sans-serif;
         background:#0b1020; color:#e2e8f0; }}
  .wrap {{ max-width:960px; margin:0 auto; }}
  h1 {{ font-size:26px; margin:0 0 4px; letter-spacing:-.02em; }}
  .sub {{ color:#94a3b8; font-size:14px; }}
  .hero {{ display:flex; gap:24px; align-items:center; flex-wrap:wrap; margin:24px 0 8px;
           padding:20px; border:1px solid #1e293b; border-radius:14px; background:#111827; }}
  .score {{ font-size:48px; font-weight:700; line-height:1 }}
  .chip {{ display:inline-block; padding:3px 10px; border-radius:999px; font-size:12px;
           font-weight:600; margin:0 6px 6px 0; color:var(--c);
           border:1px solid color-mix(in srgb, var(--c) 45%, transparent);
           background:color-mix(in srgb, var(--c) 12%, transparent); }}
  .finding {{ border:1px solid #1e293b; border-radius:10px; margin:10px 0; background:#0f172a; }}
  summary {{ cursor:pointer; padding:12px 14px; display:flex; gap:12px; align-items:center; }}
  summary::-webkit-details-marker {{ display:none; }}
  .sev {{ font-size:11px; font-weight:700; text-transform:uppercase; letter-spacing:.06em;
          padding:3px 8px; border-radius:6px; background:#1e293b; }}
  .sev-critical .sev {{ background:#7f1d1d; color:#fecaca; }}
  .sev-high .sev {{ background:#7c2d12; color:#fed7aa; }}
  .sev-medium .sev {{ background:#713f12; color:#fde68a; }}
  .sev-low .sev {{ background:#1e3a8a; color:#bfdbfe; }}
  .ftitle {{ flex:1; font-weight:600; }}
  .loc {{ color:#94a3b8; font-size:12px; font-family:ui-monospace,SFMono-Regular,Menlo,monospace; }}
  .body {{ padding:0 14px 16px; border-top:1px solid #1e293b; }}
  .meta {{ color:#64748b; font-size:12px; margin:12px 0; font-family:ui-monospace,monospace; }}
  pre {{ margin:0; padding:12px; border-radius:8px; overflow-x:auto; font-size:13px;
         font-family:ui-monospace,SFMono-Regular,Menlo,monospace; }}
  .code {{ background:#020617; border:1px solid #1e293b; }}
  .diff {{ display:grid; gap:8px; grid-template-columns:1fr 1fr; margin-top:8px; }}
  .bad {{ background:#2b0d0d; border:1px solid #7f1d1d; color:#fecaca; }}
  .good {{ background:#08211a; border:1px solid #065f46; color:#a7f3d0; }}
  .trace {{ margin:10px 0; font-size:13px; color:#94a3b8; }}
  .tag {{ font-size:10px; text-transform:uppercase; background:#1e293b; padding:2px 6px; border-radius:4px; }}
  .tag.sink {{ background:#7f1d1d; color:#fecaca; }}
  h4 {{ margin:16px 0 4px; font-size:13px; text-transform:uppercase; letter-spacing:.05em; color:#94a3b8; }}
  p {{ margin:0; }}
  footer {{ margin-top:32px; color:#475569; font-size:12px; }}
  .vbadge {{ font-size:10px; font-weight:700; text-transform:uppercase; letter-spacing:.05em;
             padding:2px 7px; border-radius:6px; background:#1e293b; color:#94a3b8; margin-left:8px; }}
  .vbadge.ok {{ background:#08211a; color:#6ee7b7; }}
  .vbadge.warn {{ background:#2b230d; color:#fcd34d; }}
  .review {{ margin-top:24px; padding:18px 20px; border:1px solid #1e293b; border-radius:12px; background:#0f172a; }}
  .review h2 {{ margin:0 0 8px; font-size:18px; }}
  .review ul {{ margin:8px 0 0 18px; padding:0; }}
  .review li {{ margin:6px 0; }}
  .review-note {{ color:#94a3b8; font-size:13px; margin:6px 0; }}
  @media (max-width:640px) {{ .diff {{ grid-template-columns:1fr; }} body {{ padding:16px; }} }}
</style></head>
<body><div class="wrap">
  <h1>{e(title)}</h1>
  <div class="sub">Generated by AegisReview {result.engine_version} · {e(datetime.now(timezone.utc).strftime('%Y-%m-%d %H:%M UTC'))}</div>
  <div class="hero">
    <div><div class="score">{result.score}</div><div class="sub">score / 100 · grade {result.grade}</div></div>
    <div style="flex:1;min-width:220px">{chips}</div>
    <div class="sub">{result.verdict}<br>{len(result.scannable_files)} files · {result.total_lines} lines · {result.duration_ms} ms</div>
  </div>
  {''.join(rows) if rows else '<div class="no-findings"><p>No findings.</p><p class="review-note"><strong>This does not mean the project is secure</strong> &mdash; it means no rule in this engine matched the scanned code. Automated analysis has blind spots.</p></div>'}
  {review_html}
  <footer>AegisReview — deterministic static analysis. {result.rules_evaluated} rules evaluated.</footer>
</div></body></html>"""


# --------------------------------------------------------------------------- #
# PDF — dependency-free writer. Emits a valid PDF 1.4 document using the
# built-in Helvetica fonts: title page header, score/verdict summary,
# severity breakdown, then one block per finding (location, code snippet,
# why-it-matters, fix). Text is wrapped and paginated; non-Latin-1 glyphs
# are replaced so the output is always well-formed.
# --------------------------------------------------------------------------- #
_PDF_PAGE_W, _PDF_PAGE_H = 595, 842  # A4
_PDF_MARGIN = 48
_PDF_LINE = 15
_PDF_LINES_PER_PAGE = 46


def _pdf_escape(text: str) -> str:
    text = text.encode("latin-1", "replace").decode("latin-1")
    return text.replace("\\", "\\\\").replace("(", "\\(").replace(")", "\\)")


def _pdf_wrap(text: str, width: int = 92) -> list[str]:
    out: list[str] = []
    for paragraph in str(text).splitlines() or [""]:
        words = paragraph.split()
        if not words:
            out.append("")
            continue
        line = ""
        for word in words:
            if len(line) + len(word) + 1 > width and line:
                out.append(line)
                line = word
            else:
                line = f"{line} {word}" if line else word
        if line:
            out.append(line)
    return out


def to_pdf(result: ScanResult, title: str = "Security Review") -> bytes:
    c = result.counts
    stamp = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M UTC")

    lines: list[tuple[str, str]] = []  # (font key, text)
    lines.append(("bold", title))
    lines.append(("reg", f"AegisReview {result.engine_version} - {stamp}"))
    lines.append(("reg", ""))
    lines.append(("bold", f"Score {result.score}/100  Grade {result.grade}  Verdict: {result.verdict}"))
    lines.append(("reg", f"{len(result.scannable_files)} files - {result.total_lines} lines - {result.duration_ms} ms"))
    lines.append(("reg", "Severity: " + "  ".join(f"{s}={c[s]}" for s in SEVERITIES)))
    lines.append(("reg", f"Rules evaluated: {result.rules_evaluated}"))
    lines.append(("bold", "Executive summary"))
    _total = sum(c.values())
    for _w in _pdf_wrap(
        f"Overall score {result.score}/100 (grade {result.grade}); verdict: {result.verdict}. "
        f"{_total} findings across {len(result.scannable_files)} files: "
        + ", ".join(f"{s}={c[s]}" for s in SEVERITIES)
        + ". Findings are deterministic rule matches with file/line evidence; confidence "
        "distinguishes dataflow-tracked matches (high) from heuristic patterns (medium/low)."
    ):
        lines.append(("reg", _w))
    _affected: dict[str, int] = {}
    for _f in result.findings:
        _affected[_f.file] = _affected.get(_f.file, 0) + 1
    if _affected:
        lines.append(("bold", "Affected files"))
        for _path, _n in sorted(_affected.items(), key=lambda kv: -kv[1])[:20]:
            lines.append(("reg", f"{_path} ({_n} finding{'s' if _n != 1 else ''})"))
    lines.append(("reg", ""))

    findings = sorted(result.findings, key=lambda x: (SEVERITIES.index(x.severity), x.file, x.line))
    if not findings:
        lines.append(("reg", "No findings."))
        lines.append(("reg", "This does NOT mean the project is secure - it means no rule"))
        lines.append(("reg", "matched the scanned code. Automated analysis has blind spots."))
    for f in findings:
        vlabel, _ = _verif(f)
        tag = f" - {vlabel}" if vlabel != VERIFICATION_LABELS["automated"] else ""
        lines.append(("bold", f"{f.severity.upper()} - {f.title}{tag}"))
        lines.append(("reg", f"{f.file}:{f.line}  {f.rule_id}  {f.cwe}  {f.owasp}  confidence {f.confidence}"))
        for snippet_line in (f.code or "").splitlines()[:3]:
            lines.append(("mono", snippet_line[:92]))
        for wrapped in _pdf_wrap(f"Why it matters: {f.why}"):
            lines.append(("reg", wrapped))
        for wrapped in _pdf_wrap(f"Fix: {f.fix_hint}"):
            lines.append(("reg", wrapped))
        if f.fix_example:
            lines.append(("reg", "Fixed example:"))
            for ex in f.fix_example.splitlines()[:6]:
                lines.append(("mono", ex[:92]))
        lines.append(("reg", ""))

    lines.append(("bold", "Scan limitations"))
    for _w in _pdf_wrap(
        "Static analysis only: no code is executed. Dependency CVE databases are not "
        "consulted - dependency findings cover version pinning only. Findings may include "
        "false positives; verify each finding in context before acting."
    ):
        lines.append(("reg", _w))
    review_lines = human_review_section(result)
    if review_lines:
        lines.append(("reg", ""))
        import re as _re
        for rl in review_lines:
            plain = _re.sub(r'\*\*|\`', '', rl)  # strip markdown emphasis for plain PDF text
            for wrapped in _pdf_wrap(plain):
                lines.append(("reg", wrapped))
    lines.append(("reg", ""))
    lines.append(("reg", f"Generated by AegisReview {result.engine_version} - deterministic static security analysis."))

    pages_lines = [lines[i:i + _PDF_LINES_PER_PAGE] for i in range(0, len(lines), _PDF_LINES_PER_PAGE)] or [[("reg", "")]]
    fonts = {"reg": ("/F1", 10), "bold": ("/F2", 11), "mono": ("/F3", 9)}

    # object table: 1 catalog, 2 pages, 3 font reg, 4 font bold, 5 font mono,
    # then per page: page object + content object
    objects: list[bytes] = []
    page_obj_ids = [6 + 2 * i for i in range(len(pages_lines))]
    kids = " ".join(f"{pid} 0 R" for pid in page_obj_ids)

    def obj(body: bytes) -> int:
        objects.append(body)
        return len(objects)  # 1-based object number == index + 1

    obj(b"<< /Type /Catalog /Pages 2 0 R >>")
    obj(f"<< /Type /Pages /Kids [{kids}] /Count {len(pages_lines)} >>".encode())
    obj(b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica /Encoding /WinAnsiEncoding >>")
    obj(b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica-Bold /Encoding /WinAnsiEncoding >>")
    obj(b"<< /Type /Font /Subtype /Type1 /BaseFont /Courier /Encoding /WinAnsiEncoding >>")

    for idx, page_lines in enumerate(pages_lines):
        content_obj_id = 7 + 2 * idx
        page_body = (
            f"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 {_PDF_PAGE_W} {_PDF_PAGE_H}] "
            f"/Contents {content_obj_id} 0 R "
            f"/Resources << /Font << /F1 3 0 R /F2 4 0 R /F3 5 0 R >> >> >>"
        ).encode()
        obj(page_body)

        stream_parts: list[str] = []
        y = _PDF_PAGE_H - _PDF_MARGIN
        for font_key, text in page_lines:
            font_name, size = fonts[font_key]
            if text:
                stream_parts.append(f"BT {font_name} {size} Tf 1 0 0 1 {_PDF_MARGIN} {y} Tm ({_pdf_escape(text)}) Tj ET")
            y -= _PDF_LINE
        footer = f"AegisReview AI - Security Review - page {idx + 1} of {len(pages_lines)}"
        stream_parts.append(
            f"BT /F1 8 Tf 1 0 0 1 {_PDF_MARGIN} 32 Tm ({_pdf_escape(footer)}) Tj ET"
        )
        stream = ("\n".join(stream_parts) + "\n").encode("latin-1", "replace")
        obj(b"<< /Length " + str(len(stream)).encode() + b" >>\nstream\n" + stream + b"endstream")

    out = bytearray(b"%PDF-1.4\n")
    offsets = [0]
    for i, body in enumerate(objects, start=1):
        offsets.append(len(out))
        out += f"{i} 0 obj\n".encode() + body + b"\nendobj\n"
    xref_pos = len(out)
    out += f"xref\n0 {len(objects) + 1}\n0000000000 65535 f \n".encode()
    for off in offsets[1:]:
        out += f"{off:010d} 00000 n \n".encode()
    out += (
        f"trailer\n<< /Size {len(objects) + 1} /Root 1 0 R >>\nstartxref\n{xref_pos}\n%%EOF\n"
    ).encode()
    return bytes(out)


def export(result: ScanResult, fmt: str, title: str = "Security Review") -> tuple[str | bytes, str]:
    """Return (content, media_type) for a format name."""
    fmt = fmt.lower()
    if fmt == "pdf":
        return to_pdf(result, title), "application/pdf"
    if fmt == "sarif":
        return json.dumps(to_sarif(result), indent=2), "application/sarif+json"
    if fmt == "json":
        return (
            json.dumps(
                {
                    "summary": result.summary(),
                    "findings": [f.to_dict() for f in result.findings],
                    "rule_breakdown": result.rule_breakdown(),
                },
                indent=2,
            ),
            "application/json",
        )
    if fmt == "markdown" or fmt == "md":
        return to_markdown(result, title), "text/markdown"
    return to_html(result, title), "text/html"
