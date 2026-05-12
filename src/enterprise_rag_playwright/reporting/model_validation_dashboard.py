from __future__ import annotations

import html
import json
from pathlib import Path
from typing import Any


def _json_for_html(payload: Any) -> str:
    return json.dumps(payload, ensure_ascii=False).replace('</', '<\\/')


def write_html_dashboard(
    path: Path,
    rows: list[dict[str, Any]],
    summary: dict[str, Any],
    gate: dict[str, Any],
    backend_results: dict[str, Any],
    global_issues: dict[str, Any],
) -> None:
    """Write a self-contained interactive HTML validation dashboard.

    No external CDN is used so the artifact can be shared inside enterprise
    networks and opened directly from disk.
    """
    path.parent.mkdir(parents=True, exist_ok=True)
    payload = {
        'rows': rows,
        'summary': summary,
        'gate': gate,
        'backend_results': backend_results,
        'global_issues': global_issues,
    }
    data_json = _json_for_html(payload)
    title = 'Enterprise RAG Model Validation Matrix'
    html_text = f'''<!doctype html>
<html lang="en">
<head>
  <meta charset="utf-8" />
  <meta name="viewport" content="width=device-width, initial-scale=1" />
  <title>{html.escape(title)}</title>
  <style>
    :root {{ --bg:#0f172a; --panel:#111827; --card:#1f2937; --text:#e5e7eb; --muted:#9ca3af; --pass:#22c55e; --fail:#ef4444; --warn:#f59e0b; --line:#334155; --link:#93c5fd; }}
    * {{ box-sizing:border-box; }}
    body {{ margin:0; font-family:Inter,Segoe UI,Arial,sans-serif; background:linear-gradient(135deg,#0f172a,#111827); color:var(--text); }}
    header {{ padding:28px 32px 16px; border-bottom:1px solid var(--line); position:sticky; top:0; background:rgba(15,23,42,.96); z-index:10; backdrop-filter:blur(8px); }}
    h1 {{ margin:0 0 6px; font-size:28px; }}
    .subtitle {{ color:var(--muted); font-size:14px; }}
    .wrap {{ padding:24px 32px 48px; }}
    .cards {{ display:grid; grid-template-columns:repeat(auto-fit,minmax(180px,1fr)); gap:14px; margin-bottom:18px; }}
    .card {{ background:rgba(31,41,55,.9); border:1px solid var(--line); border-radius:16px; padding:16px; box-shadow:0 10px 30px rgba(0,0,0,.18); }}
    .metric {{ font-size:26px; font-weight:700; margin-top:6px; }}
    .label {{ color:var(--muted); font-size:12px; text-transform:uppercase; letter-spacing:.08em; }}
    .pass {{ color:var(--pass); }} .fail {{ color:var(--fail); }} .warn {{ color:var(--warn); }}
    .toolbar {{ display:flex; flex-wrap:wrap; gap:10px; margin:18px 0; align-items:center; }}
    input, select, button {{ background:#0b1220; color:var(--text); border:1px solid var(--line); border-radius:10px; padding:10px 12px; }}
    input {{ min-width:280px; flex:1; }} button {{ cursor:pointer; }} button:hover {{ border-color:var(--link); }}
    .grid2 {{ display:grid; grid-template-columns:1.35fr .65fr; gap:16px; }}
    @media(max-width:1000px) {{ .grid2 {{ grid-template-columns:1fr; }} }}
    table {{ width:100%; border-collapse:separate; border-spacing:0; background:rgba(17,24,39,.88); border:1px solid var(--line); border-radius:16px; overflow:hidden; }}
    th,td {{ padding:10px 12px; border-bottom:1px solid var(--line); vertical-align:top; font-size:13px; }}
    th {{ color:#cbd5e1; text-align:left; position:sticky; top:112px; background:#111827; cursor:pointer; z-index:8; }}
    tr:hover td {{ background:rgba(59,130,246,.08); }}
    code {{ color:#bfdbfe; white-space:pre-wrap; }}
    .pill {{ display:inline-block; border-radius:999px; padding:3px 8px; font-size:12px; font-weight:700; }}
    .pill.pass {{ background:rgba(34,197,94,.12); }} .pill.fail {{ background:rgba(239,68,68,.12); }}
    .bar {{ height:8px; background:#0b1220; border-radius:999px; overflow:hidden; margin-top:8px; }}
    .fill {{ height:100%; background:linear-gradient(90deg,#ef4444,#f59e0b,#22c55e); }}
    details {{ background:rgba(17,24,39,.88); border:1px solid var(--line); border-radius:14px; padding:12px; margin-bottom:12px; }}
    summary {{ cursor:pointer; font-weight:700; }}
    .small {{ color:var(--muted); font-size:12px; white-space:pre-wrap; }}
    .section-title {{ margin:22px 0 10px; font-size:18px; }}
  </style>
</head>
<body>
<header>
  <h1>{html.escape(title)}</h1>
  <div class="subtitle">Interactive validation dashboard for RAG-generated Playwright automation scripts. Search, filter, sort, and review gate failures.</div>
</header>
<div class="wrap">
  <div id="cards" class="cards"></div>
  <div class="toolbar">
    <input id="search" placeholder="Search step, method, page, locator, explanation..." />
    <select id="statusFilter"><option value="">All statuses</option><option value="PASS">PASS</option><option value="FAIL">FAIL</option></select>
    <select id="pageFilter"><option value="">All pages</option></select>
    <button onclick="downloadVisibleCsv()">Download visible CSV</button>
    <button onclick="resetFilters()">Reset</button>
  </div>
  <div class="grid2">
    <div>
      <h2 class="section-title">Step-level validation matrix</h2>
      <div style="overflow:auto; max-height:70vh; border-radius:16px;">
        <table id="matrix"><thead><tr id="thead"></tr></thead><tbody id="tbody"></tbody></table>
      </div>
    </div>
    <aside>
      <h2 class="section-title">Gate and backend details</h2>
      <div id="details"></div>
    </aside>
  </div>
</div>
<script>
const DATA = {data_json};
const columns = [
  ['step_id','Step'], ['status','Status'], ['input_step','Functional step'], ['actual_call','Actual call'],
  ['actual_page','Page'], ['actual_method','Method'], ['actual_locator_key','Locator'],
  ['mapped','Mapped'], ['method_exists','Method exists'], ['locator_exists','Locator exists'],
  ['token_f1','Token F1'], ['rougeL','ROUGE-L'], ['bleu','BLEU'], ['explanation','Explanation']
];
let sortKey = 'step_index'; let sortAsc = true; let visibleRows = [];
function fmt(v) {{ if(v===null || v===undefined || v==='') return ''; if(typeof v==='number') return Number.isInteger(v) ? String(v) : v.toFixed(4); return String(v); }}
function pct(v) {{ return ((Number(v||0))*100).toFixed(1)+'%'; }}
function esc(s) {{ return String(s).replace(/[&<>"']/g, m=>({{'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}}[m])); }}
function card(label, value, cls='') {{ return `<div class="card"><div class="label">${{esc(label)}}</div><div class="metric ${{cls}}">${{esc(value)}}</div></div>`; }}
function renderCards() {{
  const s = DATA.summary || {{}}; const g = DATA.gate || {{}}; const statusCls = g.status === 'passed' ? 'pass' : 'fail';
  document.getElementById('cards').innerHTML = [
    card('Gate status', (g.status||'unknown').toUpperCase(), statusCls),
    card('Total steps', fmt(s.total_steps)),
    card('Step coverage', pct(s.step_coverage), Number(s.step_coverage)>=.95?'pass':'fail'),
    card('Method accuracy', pct(s.method_existence_accuracy), Number(s.method_existence_accuracy)>=1?'pass':'fail'),
    card('Locator accuracy', pct(s.locator_reference_accuracy), Number(s.locator_reference_accuracy)>=.95?'pass':'fail'),
    card('Spec shape', pct(s.spec_shape_compliance), Number(s.spec_shape_compliance)>=1?'pass':'fail'),
    card('Avg token F1', pct(s.avg_token_f1), Number(s.avg_token_f1)>=.8?'pass':'warn'),
    card('Avg ROUGE-L', pct(s.avg_rougeL), Number(s.avg_rougeL)>=.75?'pass':'warn'),
    card('Avg BLEU', pct(s.avg_bleu), Number(s.avg_bleu)>=.2?'pass':'warn')
  ].join('');
}}
function renderFilters() {{
  const pages = [...new Set((DATA.rows||[]).map(r=>r.actual_page).filter(Boolean))].sort();
  document.getElementById('pageFilter').innerHTML = '<option value="">All pages</option>' + pages.map(p=>`<option>${{esc(p)}}</option>`).join('');
}}
function filteredRows() {{
  const q = document.getElementById('search').value.toLowerCase(); const st = document.getElementById('statusFilter').value; const pg = document.getElementById('pageFilter').value;
  return (DATA.rows||[]).filter(r => (!st || r.status===st) && (!pg || r.actual_page===pg) && (!q || JSON.stringify(r).toLowerCase().includes(q)));
}}
function renderTable() {{
  document.getElementById('thead').innerHTML = columns.map(([k,n])=>`<th onclick="sortBy('${{k}}')">${{esc(n)}}</th>`).join('');
  let rows = filteredRows(); rows.sort((a,b)=>{{ const av=a[sortKey]??'', bv=b[sortKey]??''; return (av>bv?1:av<bv?-1:0)*(sortAsc?1:-1); }}); visibleRows=rows;
  document.getElementById('tbody').innerHTML = rows.map(r=>`<tr>${{columns.map(([k])=>cell(k,r[k],r)).join('')}}</tr>`).join('');
}}
function cell(k,v,r) {{
  if(k==='status') return `<td><span class="pill ${{v==='PASS'?'pass':'fail'}}">${{esc(fmt(v))}}</span></td>`;
  if(k==='actual_call') return `<td><code>${{esc(fmt(v))}}</code></td>`;
  if(['token_f1','rougeL','bleu'].includes(k)) return `<td>${{esc(fmt(v))}}<div class="bar"><div class="fill" style="width:${{Math.max(0,Math.min(1,Number(v||0)))*100}}%"></div></div></td>`;
  return `<td>${{esc(fmt(v))}}</td>`;
}}
function sortBy(k) {{ sortAsc = sortKey===k ? !sortAsc : true; sortKey=k; renderTable(); }}
function renderDetails() {{
  const g = DATA.gate||{{}}, b=DATA.backend_results||{{}}, gi=DATA.global_issues||{{}};
  const failureList = (g.failures||[]).map(f=>`<li>${{esc(f.metric)}}: ${{esc(fmt(f.value))}} ${{esc(f.operator||'')}} ${{esc(fmt(f.threshold))}}</li>`).join('') || '<li>No gate failures.</li>';
  document.getElementById('details').innerHTML = `
    <details open><summary>Gate failures</summary><ul>${{failureList}}</ul></details>
    <details><summary>Backend results</summary><pre class="small">${{esc(JSON.stringify(b,null,2))}}</pre></details>
    <details><summary>Global architecture issues</summary><pre class="small">${{esc(JSON.stringify(gi,null,2))}}</pre></details>
    <details><summary>Summary JSON</summary><pre class="small">${{esc(JSON.stringify(DATA.summary,null,2))}}</pre></details>`;
}}
function downloadVisibleCsv() {{
  const keys = columns.map(c=>c[0]); const lines=[keys.join(',')];
  visibleRows.forEach(r=>lines.push(keys.map(k=>'"'+String(r[k]??'').replaceAll('"','""')+'"').join(',')));
  const blob=new Blob([lines.join('\n')],{{type:'text/csv'}}); const a=document.createElement('a'); a.href=URL.createObjectURL(blob); a.download='visible_model_validation_matrix.csv'; a.click(); URL.revokeObjectURL(a.href);
}}
function resetFilters() {{ document.getElementById('search').value=''; document.getElementById('statusFilter').value=''; document.getElementById('pageFilter').value=''; renderTable(); }}
['search','statusFilter','pageFilter'].forEach(id=>document.getElementById(id).addEventListener('input', renderTable));
renderCards(); renderFilters(); renderTable(); renderDetails();
</script>
</body>
</html>'''
    path.write_text(html_text, encoding='utf-8')


def write_markdown_report(path: Path, summary: dict[str, Any], gate: dict[str, Any], artifacts: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    failures = gate.get('failures') or []
    lines = [
        '# Enterprise RAG Model Validation Matrix Report',
        '',
        f"Gate status: **{str(gate.get('status', 'unknown')).upper()}**",
        '',
        '## Summary',
        '',
        '| Metric | Value |',
        '|---|---:|',
    ]
    for key in ['total_steps','step_coverage','method_existence_accuracy','locator_reference_accuracy','spec_shape_compliance','avg_token_f1','avg_rougeL','avg_bleu','golden_available']:
        lines.append(f"| {key} | {summary.get(key, '')} |")
    lines += ['', '## Gate failures', '']
    if failures:
        for failure in failures:
            lines.append(f"- `{failure.get('metric')}` value `{failure.get('value')}` expected `{failure.get('operator')}` `{failure.get('threshold')}`")
    else:
        lines.append('- No gate failures.')
    lines += ['', '## Artifacts', '']
    for key, value in artifacts.items():
        lines.append(f"- `{key}`: `{value}`")
    path.write_text('\n'.join(lines) + '\n', encoding='utf-8')
