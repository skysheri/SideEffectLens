"""Generate a standalone, searchable HTML report without third-party scripts."""
from __future__ import annotations
import html
import json
from pathlib import Path
from .model import LensError, SCHEMA_VERSION


def read_report(path: Path) -> dict:
    try:
        if path.stat().st_size > 64 * 1024 * 1024:
            raise LensError("Report exceeds size limit")
        data = json.loads(path.read_text(encoding="utf-8"))
        if not isinstance(data, dict) or data.get("schema") != SCHEMA_VERSION or data.get("type") not in {"run", "comparison"}:
            raise LensError("Invalid report schema")
        return data
    except (OSError, ValueError) as exc:
        raise LensError("Cannot read report") from exc


def write_json(path: Path, data: dict) -> None:
    path.write_text(json.dumps(data, indent=2, ensure_ascii=True) + "\n", encoding="utf-8")


def render(data: dict) -> str:
    is_run = data["type"] == "run"
    records = data["effects"] if is_run else data["rows"]
    key = "effect" if is_run else "status"
    kinds = ("created", "modified", "deleted") if is_run else ("new", "missing", "changed", "same")
    esc = lambda value: html.escape(str(value), quote=True)
    cards = "".join(f'<button class="metric" data-kind="{k}"><span>{k.title()}</span><strong>{sum(r[key] == k for r in records)}</strong></button>' for k in kinds)
    risky = {(x["path"], x["effect"]) for x in data.get("violations", [])}
    rows = []
    for r in records:
        kind = r[key]
        detail = json.dumps({k:v for k,v in r.items() if k not in {"path",key}}, indent=2)
        rows.append(f'<tr data-kind="{esc(kind)}"><td><span class="pill {esc(kind)}">{esc(kind)}</span></td><td><code>{esc(r["path"])}</code></td><td>{"Policy violation" if (r["path"],kind) in risky else ""}<details><summary>Details</summary><pre>{esc(detail)}</pre></details></td></tr>')
    state = (f'{data["status"]} · exit {data["exit_code"]} · {len(risky)} policy violations' if is_run else
             f'{"Changes detected" if data["regression"] else "No regression"} · exits {data["baseline_exit"]} → {data["candidate_exit"]}')
    return f"""<!doctype html><html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><meta http-equiv="Content-Security-Policy" content="default-src 'none'; style-src 'unsafe-inline'; script-src 'unsafe-inline';"><title>SideEffectLens report</title>
<style>
:root{{color-scheme:dark;font:15px system-ui;background:#10161c;color:#dbe8ed}}*{{box-sizing:border-box}}body{{margin:0 auto;max-width:1160px;padding:32px 22px}}header{{border-bottom:1px solid #33424d;padding-bottom:24px}}h1{{font-size:clamp(26px,4vw,44px);margin:8px 0;letter-spacing:-.04em}}.brand{{color:#65dfbd;font-weight:700;letter-spacing:.12em}}p{{color:#a4b9c4}}.metrics{{display:grid;grid-template-columns:repeat(auto-fit,minmax(125px,1fr));gap:12px;margin:25px 0}}button,input{{font:inherit;color:inherit;background:#17232d;border:1px solid #37505e;border-radius:9px;padding:12px}}button{{cursor:pointer}}button:hover,button:focus-visible,input:focus-visible{{border-color:#65dfbd;outline:2px solid #65dfbd}}.metric{{display:grid;text-align:left;gap:8px}}.metric strong{{font-size:32px}}.metric[aria-pressed=true]{{border-color:#65dfbd;background:#22443e}}.toolbar{{display:flex;gap:10px;flex-wrap:wrap;align-items:center;margin:16px 0}}input{{flex:1;min-width:160px}}.table{{overflow:auto}}table{{width:100%;border-collapse:collapse;text-align:left}}td,th{{padding:12px;border-bottom:1px solid #33424d;vertical-align:top}}td code{{overflow-wrap:anywhere}}pre{{white-space:pre-wrap;overflow-wrap:anywhere;font-size:12px}}.pill{{display:inline-block;padding:4px 8px;border-radius:6px;background:#263743}}.created,.new{{color:#65dfbd}}.modified,.changed{{color:#f6c36a}}.deleted,.missing{{color:#ffaaa4}}.same{{color:#a8bbc6}}summary{{cursor:pointer;color:#65dfbd}}footer{{margin:30px 0;color:#a4b9c4;font-size:12px}}
</style></head><body><header><div class="brand">SIDE EFFECT LENS / LOCAL REPORT</div><h1>{"Workspace effects" if is_run else "Release comparison"}</h1><p>{esc(state)}</p></header><section class="metrics" aria-label="Filter by category">{cards}</section><div class="toolbar"><input id="search" aria-label="Search paths" placeholder="Filter workspace paths…"><button id="reset">Show all</button><span id="count" aria-live="polite"></span></div><div class="table"><table><thead><tr><th>Effect</th><th>Relative path</th><th>Evidence</th></tr></thead><tbody>{"".join(rows)}</tbody></table></div><footer>Generated locally. Hashes and relative paths may still be sensitive; review before sharing. This report describes final workspace state, not all runtime activity.</footer>
<script>
const search=document.querySelector('#search'), buttons=[...document.querySelectorAll('.metric')], rows=[...document.querySelectorAll('tbody tr')];let kind='';
function filter(){{let n=0;for(const r of rows){{r.hidden=!!((kind&&r.dataset.kind!==kind)||!r.cells[1].textContent.toLowerCase().includes(search.value.toLowerCase()));if(!r.hidden)n++;}}document.querySelector('#count').textContent=n+' / '+rows.length+' paths';for(const b of buttons)b.setAttribute('aria-pressed',String(b.dataset.kind===kind));}}
for(const b of buttons)b.addEventListener('click',()=>{{kind=kind===b.dataset.kind?'':b.dataset.kind;filter();}});search.addEventListener('input',filter);document.querySelector('#reset').addEventListener('click',()=>{{kind='';search.value='';filter();}});filter();
</script></body></html>"""


def write_html(path: Path, data: dict) -> None:
    path.write_text(render(data), encoding="utf-8")
