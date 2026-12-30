"""Render an AuditResult as Markdown, JSON or a self-contained HTML page."""
from __future__ import annotations

import html
import json

from .models import AuditResult

_STATUS_MARK = {"pass": "✅", "warn": "⚠️", "fail": "❌", "unknown": "❔"}


def to_json(results: list[AuditResult], include_snapshot: bool = False) -> str:
    payload = [r.to_dict(include_snapshot=include_snapshot) for r in results]
    return json.dumps(payload if len(payload) != 1 else payload[0],
                      indent=2, ensure_ascii=False)


def to_markdown(results: list[AuditResult]) -> str:
    lines: list[str] = []
    if len(results) > 1:
        lines += ["# Repository health summary", "",
                  "| Repository | Score | Grade |", "| --- | ---: | --- |"]
        for r in sorted(results, key=lambda x: x.overall, reverse=True):
            lines.append(f"| {r.full_name} | {r.overall:.2f} / 10 | {r.grade} |")
        lines.append("")
    for r in results:
        lines += [f"## {r.full_name} — {r.overall:.2f} / 10 (grade {r.grade})", "",
                  f"Audited {r.audited_at} from {r.source}.", ""]
        cats = r.by_category()
        lines += ["| Category | Score |", "| --- | ---: |"]
        for name, score in cats.items():
            lines.append(f"| {name} | {'n/a' if score is None else f'{score:.2f}'} |")
        lines += ["", "| | Check | Score | Detail |", "| --- | --- | ---: | --- |"]
        for c in r.checks:
            score = "n/a" if c.score is None else f"{c.score:.1f}"
            detail = c.detail.replace("|", "\\|")
            lines.append(f"| {_STATUS_MARK[c.status]} | {c.title} | {score} | {detail} |")
        fixes = [c for c in r.checks if c.status in ("fail", "warn") and c.remediation]
        if fixes:
            lines += ["", "### Suggested fixes", ""]
            for c in sorted(fixes, key=lambda x: (x.score or 0)):
                lines.append(f"- **{c.title}** ({c.score:.1f}/10): {c.remediation}")
        for warning in r.warnings:
            lines.append(f"\n> Note: {warning}")
        lines.append("")
    return "\n".join(lines)


_HTML_CSS = """
body{font-family:system-ui,sans-serif;margin:2rem auto;max-width:960px;padding:0 1rem;
 color:#1c2430;background:#f7f8fa}h1{font-size:1.4rem}.card{background:#fff;border:1px solid
 #dde3ea;border-radius:10px;padding:1rem 1.25rem;margin-bottom:1rem}.score{font-size:2rem;
 font-weight:700}.grade{display:inline-block;padding:.1rem .5rem;border-radius:6px;
 background:#e8eef7;font-weight:600}table{width:100%;border-collapse:collapse}
 td,th{padding:.4rem .5rem;border-bottom:1px solid #edf0f4;text-align:left;font-size:.92rem}
 .bar{height:8px;background:#edf0f4;border-radius:4px;min-width:90px}
 .bar i{display:block;height:100%;border-radius:4px;background:#2f9e44}
 .bar.low i{background:#e03131}.bar.mid i{background:#f08c00}
 button{margin-right:.4rem;padding:.3rem .7rem;border:1px solid #c9d2de;border-radius:6px;
 background:#fff;cursor:pointer}button.active{background:#1c2430;color:#fff}
"""

_HTML_JS = """
document.querySelectorAll('[data-filter]').forEach(btn=>{
 btn.addEventListener('click',()=>{
  document.querySelectorAll('[data-filter]').forEach(b=>b.classList.remove('active'));
  btn.classList.add('active');
  const want=btn.dataset.filter;
  document.querySelectorAll('tr[data-status]').forEach(row=>{
   row.style.display=(want==='all'||row.dataset.status===want)?'':'none';});
 });});
"""


def _bar(score: float | None) -> str:
    if score is None:
        return "n/a"
    cls = "bar" if score >= 8 else "bar mid" if score >= 4 else "bar low"
    return f'<div class="{cls}"><i style="width:{score * 10:.0f}%"></i></div>'


def to_html(results: list[AuditResult]) -> str:
    cards = []
    for r in results:
        rows = []
        for c in r.checks:
            score = "n/a" if c.score is None else f"{c.score:.1f}"
            rows.append(
                f'<tr data-status="{c.status}"><td>{_STATUS_MARK[c.status]}</td>'
                f"<td>{html.escape(c.title)}<br><small>{html.escape(c.category)}"
                f"</small></td><td>{score}</td><td>{_bar(c.score)}</td>"
                f"<td>{html.escape(c.detail)}"
                + (f"<br><small>{html.escape(c.remediation)}</small>"
                   if c.remediation and c.status in ("fail", "warn") else "")
                + "</td></tr>"
            )
        cards.append(
            f'<section class="card"><h2>{html.escape(r.full_name)}</h2>'
            f'<p><span class="score">{r.overall:.2f}</span> / 10 '
            f'<span class="grade">grade {r.grade}</span> '
            f"<small>audited {html.escape(r.audited_at)} via {r.source}</small></p>"
            "<table><thead><tr><th></th><th>Check</th><th>Score</th><th></th>"
            f"<th>Detail</th></tr></thead><tbody>{''.join(rows)}</tbody></table>"
            "</section>"
        )
    filters = "".join(
        f'<button data-filter="{name}"{" class=active" if name == "all" else ""}>'
        f"{name}</button>"
        for name in ("all", "pass", "warn", "fail", "unknown")
    )
    return (
        "<!DOCTYPE html><html lang=\"en\"><head><meta charset=\"utf-8\">"
        "<title>Repository health report</title>"
        f"<style>{_HTML_CSS}</style></head><body>"
        f"<h1>Repository health report</h1><p>{filters}</p>"
        + "".join(cards)
        + f"<script>{_HTML_JS}</script></body></html>"
    )


def render(results: list[AuditResult], fmt: str,
           include_snapshot: bool = False) -> str:
    if fmt == "json":
        return to_json(results, include_snapshot)
    if fmt == "html":
        return to_html(results)
    if fmt == "md":
        return to_markdown(results)
    raise ValueError(f"unknown format: {fmt}")
