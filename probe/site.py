"""Build the web page, the feed and a copy of the data.

    python -m probe.site data site

The data comes from runs of third-party code: everything is escaped here.
"""
import csv
import json
import shutil
import sys
from email.utils import format_datetime
from datetime import datetime, timezone
from html import escape
from pathlib import Path
from urllib.parse import quote

REPO = "https://github.com/jesusborobia3/octoprint2-plugins"
WEB = "https://jesusborobia3.github.io/octoprint2-plugins/"
LABEL = {
    "broken": "Breaks",
    "errors": "New errors",
    "downgrades": "Downgrades OctoPrint",
    "no-new-errors": "No new errors",
    "already-broken": "Did not load on 1.11 either",
    "not-installable": "Could not be installed",
    "untested": "Not tested",
}
BAD = ("broken", "errors", "downgrades")
COMM = ("It uses octoprint.util.comm without importing it. OctoPrint 1.11 had it loaded already, 2 does not. "
        "The fix is one line, \"import octoprint.util.comm\". It can also work by luck, "
        "if another of your plugins imports that module first.")


def e(x):
    return escape(str(x if x is not None else ""), quote=True)


def hint(p):
    if any("'octoprint.util' has no attribute 'comm'" in (x["message"] or "") for x in p["errors"]):
        return COMM
    return None


def anchor(i):
    return quote(i.lower(), safe="-_.")


def details(p, links=()):
    out = [f"<p>{e(p['reason'][:1].upper() + p['reason'][1:])}.</p>"]
    if p.get("old_error"):
        out.append(f"<p>On 1.11: <code>{e(p['old_error'])}</code></p>")
    if p.get("detail"):
        out.append(f"<p>pip: <code>{e(p['detail'])}</code></p>")
    if p.get("replaced"):
        out.append(f"<p>Its requirements do not fit OctoPrint 2, so pip removes it and installs {e(p['replaced'])}, "
                   "also from the plugin manager.</p>")
    if p.get("kept") == "no-new-errors":
        out.append("<p>If you already had it before the update to 2, it loads and logs no new errors.</p>")
    for x in p["errors"]:
        where = f" <small>{e(x['where'])}</small>" if x["where"] else ""
        out.append(f"<p><code>{e(x['message'])}</code>{where}</p>")
    if hint(p):
        out.append(f"<p>{e(hint(p))}</p>")
    if p.get("old_tools"):
        out.append("<p>pip could only install it with an old setuptools (below 66).</p>")
    for x in links:
        out.append(f'<p><a href="{e(x["url"])}">{e(x["text"])}</a></p>')
    return "".join(out)


def row(p, links=(), change=None):
    a = anchor(p["id"])
    title = e(p["title"] or p["id"])
    link = p["homepage"] or p["page"]
    name = f'<a href="{e(link)}" rel="nofollow">{title}</a>' if link else title
    gone = " <small>abandoned</small>" if p["abandoned"] else ""
    history = ""
    if change:
        history = f'<br><small>Changed on {e(change["date"])}, before: {e(LABEL[change["from"]])}</small>'
    body = details(p, links if p["verdict"] in BAD else ()) if p["verdict"] != "no-new-errors" or p.get("old_error") or p.get("old_tools") else ""
    return (f'<tr id="{e(a)}" data-v="{p["verdict"]}" data-n="{e((p["id"] + "|" + (p["title"] or "")).lower())}">'
            f'<td>{name}{gone}<br><small><a href="#{e(a)}">{e(p["id"])}</a> {e(p["version"] or "")}</small></td>'
            f'<td class="num">{p["instances"]:,}</td>'
            f'<td><span class="v {p["verdict"]}">{LABEL[p["verdict"]]}</span>{history}{body}</td></tr>')


CSS = """
:root{color-scheme:light dark;--line:#8884;--bad:#b3261e;--warn:#8a5a00;--ok:#1c6b35}
@media(prefers-color-scheme:dark){:root{--bad:#ff9d94;--warn:#f0bf62;--ok:#86d79c}}
body{font:16px/1.5 system-ui,sans-serif;max-width:62rem;margin:0 auto;padding:1rem}
table{border-collapse:collapse;width:100%}td,th{padding:.5rem;border-bottom:1px solid var(--line);text-align:left;vertical-align:top}
.num{text-align:right;font-variant-numeric:tabular-nums}td p{margin:.3rem 0}code{overflow-wrap:anywhere;font-size:.85em}
.v{font-weight:600}.broken{color:var(--bad)}.errors,.downgrades,.already-broken,.not-installable{color:var(--warn)}.no-new-errors{color:var(--ok)}
input,select,textarea{font:inherit;padding:.4rem;max-width:100%;box-sizing:border-box}textarea{width:100%}
form{display:flex;gap:.5rem;flex-wrap:wrap;margin:1rem 0}#q{flex:1;min-width:12rem}tr:target{outline:2px solid currentColor}
/* phones: one card per row instead of a table wider than the screen */
@media (max-width:700px){thead{display:none}table,tbody,tr,td{display:block}tr[hidden]{display:none}tr{border-bottom:1px solid #8886;padding:.6em 0}td,td.n,td.num{border:0;padding:.1em 0;text-align:left;overflow-wrap:anywhere}td:empty{display:none}td:nth-child(2):not(:empty)::before{content:"Installs: ";font-size:85%;opacity:.7}}
"""
JS = """
const rows=[...document.querySelectorAll('tbody tr')],q=document.getElementById('q'),v=document.getElementById('v'),
list=document.getElementById('list'),count=document.getElementById('count'),missing=document.getElementById('missing');
const key=s=>s.toLowerCase().replace(/[^a-z0-9]/g,'');
function show(){
  const names=list.value.split(/[\\n,;]+/).map(s=>s.replace(/\\(.*/,'').trim()).filter(s=>key(s)),found=new Set();
  let n=0;
  for(const r of rows){
    const own=r.dataset.n.split('|').map(key);
    const hit=names.filter(x=>own.includes(key(x))||own.includes('octoprint'+key(x))||own.includes(key(x).replace(/^octoprint/,'')));
    hit.forEach(x=>found.add(x));
    const ok=(!names.length||hit.length)&&(!v.value||r.dataset.v===v.value)&&r.dataset.n.includes(q.value.trim().toLowerCase());
    r.hidden=!ok;n+=ok;
  }
  count.textContent=n+' of '+rows.length+' plugins';
  const no=names.filter(x=>!found.has(x));
  missing.textContent=no.length?'Not found in the plugin repository: '+no.join(', '):'';
}
const params=new URLSearchParams(location.search);
q.value=params.get('q')||'';
const verdict=params.get('v');
if([...v.options].some(o=>o.value===verdict))v.value=verdict;

function updateFilters(){
  show();
  const url=new URL(location.href);
  for(const [name,value] of [['q',q.value],['v',v.value]]){
    if(value)url.searchParams.set(name,value);
    else url.searchParams.delete(name);
  }
  history.replaceState(history.state,'',url);
}
for(const x of [q,v])x.addEventListener('input',updateFilters);
// The pasted plugin list is local to this page, never part of a shared URL.
list.addEventListener('input',show);
document.querySelector('form').addEventListener('submit',x=>x.preventDefault());
show();
"""


def page(d, links=None, events=()):
    links = links or {}
    latest = {}
    for event in events:
        i = event["id"]
        if i not in latest or event["date"] > latest[i]["date"]:
            latest[i] = event
    ps = d["plugins"]
    n = {k: [p for p in ps if p["verdict"] == k] for k in LABEL}
    total = sum(p["instances"] for p in ps)
    bad = n["broken"] + n["errors"]
    down = n["downgrades"]
    fixes = sum(any("/pull/" in x["url"] for x in links.get(p["id"], ())) for p in bad + down)
    loaded = len(n["no-new-errors"])
    affected = "plugin breaks or logs" if len(bad) == 1 else "plugins break or log"
    other = "other" if len(down) == 1 else "others"
    load = "loads" if loaded == 1 else "load"
    have = "has" if fixes == 1 else "have"
    order = {k: i for i, k in enumerate(LABEL)}
    rows = sorted(ps, key=lambda p: (order[p["verdict"]] > 2, -p["instances"], p["id"].lower()))
    options = "".join(f'<option value="{k}">{LABEL[k]} ({len(n[k])})</option>' for k in LABEL)
    return f"""<!doctype html>
<html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>Which OctoPrint plugins work with OctoPrint 2?</title>
<meta name="description" content="{len(ps)} plugins installed and used on OctoPrint {e(d['old'])} and {e(d['new'])}, with the errors that are new.">
<link rel="alternate" type="application/rss+xml" title="Verdict changes" href="feed.xml">
<style>{CSS}</style></head><body>
<h1>Which OctoPrint plugins work with OctoPrint 2?</h1>
<p>Every week, each of the {len(ps)} plugins of the <a href="https://plugins.octoprint.org">OctoPrint plugin repository</a>
is installed on OctoPrint {e(d['old'])} and on {e(d['new'])}. Both print a small file on the virtual printer, and the logs are compared.
Last run: {e(d['generated'])}.</p>
<p><strong>{len(bad)} {affected} new errors on OctoPrint 2.</strong>
{f"Installing {len(down)} {other} replaces OctoPrint 2 with 1.11. " if down else ""}{loaded} {load} without new errors, and {len(ps) - len(bad) - len(down) - loaded} could not be compared.
{f"{fixes} of the plugins with problems {have} a fix on GitHub that the plugin manager does not install yet. It is linked in their row." if fixes else ""}</p>
<p>The test does not look at the browser side of a plugin and has no real printer, sensors or accounts,
so “{LABEL['no-new-errors']}” does not promise that every feature works.
<a href="{REPO}#what-is-tested">How it is tested</a>. Unofficial, not affiliated with OctoPrint.</p>
<form><input id="q" type="search" placeholder="Search a plugin" aria-label="Search a plugin">
<select id="v" aria-label="Result"><option value="">All results</option>{options}</select></form>
<details><summary>Check all your plugins at once</summary>
<p><label for="list">Paste the names or identifiers, one per line. Nothing leaves your browser.</label></p>
<textarea id="list" rows="5"></textarea><p id="missing" role="status"></p></details>
<p id="count" role="status">{len(ps)} plugins</p>
<table><thead><tr><th>Plugin</th><th class="num">Installs</th><th>On OctoPrint 2</th></tr></thead>
<tbody>
{chr(10).join(row(p, links.get(p["id"], ()), latest.get(p["id"])) for p in rows)}
</tbody></table>
<p>“Installs” is the number of instances seen in the last month by OctoPrint's anonymous usage tracking ({total:,} in total).</p>
<p><a href="index.json">Data (JSON)</a> · <a href="index.csv">Data (CSV)</a> · <a href="feed.xml">RSS of changes</a> · <a href="{REPO}">Code</a> ·
<a href="{REPO}/issues">Report a wrong row</a>. The code was written by an AI agent.</p>
<script>{JS}</script><script data-goatcounter="https://jesusbs14.goatcounter.com/count" async src="https://gc.zgo.at/count.js"></script>
</body></html>
"""


def feed(events):
    items = []
    for x in events[:50]:
        when = format_datetime(datetime.fromisoformat(x["date"]).replace(tzinfo=timezone.utc))
        title = f"{x['title'] or x['id']}: {LABEL[x['from']]} → {LABEL[x['to']]}"
        link = f"{WEB}#{anchor(x['id'])}"
        items.append(f"<item><title>{e(title)}</title><link>{e(link)}</link>"
                     f'<guid isPermaLink="false">{e(x["id"])}-{e(x["date"])}-{x["to"]}</guid><pubDate>{when}</pubDate></item>')
    return ('<?xml version="1.0" encoding="UTF-8"?>\n<rss version="2.0"><channel><title>OctoPrint 2 plugin results</title>'
            f"<link>{WEB}</link><description>Plugins whose result on OctoPrint 2 changed</description>{''.join(items)}</channel></rss>\n")


CSV_COLUMNS = ("id", "title", "version", "instances", "verdict", "reason", "homepage")


def spreadsheet_cell(value):
    if isinstance(value, str) and (
        value.startswith(("\t", "\r", "\n"))
        or value.lstrip()[:1] in ("=", "+", "-", "@", "＝", "＋", "－", "＠")
    ):
        return "'" + value
    return value


def write_csv(path, plugins):
    with path.open("w", encoding="utf-8", newline="") as stream:
        writer = csv.writer(stream)
        writer.writerow(CSV_COLUMNS)
        for p in plugins:
            writer.writerow(spreadsheet_cell(p.get(key)) for key in CSV_COLUMNS)


def build(data, out):
    data, out = Path(data), Path(out)
    out.mkdir(parents=True, exist_ok=True)
    d = json.loads((data / "index.json").read_text())
    events = json.loads((data / "events.json").read_text())
    (out / "index.html").write_text(page(d, json.loads((data / "links.json").read_text()), events))
    (out / "feed.xml").write_text(feed(events))
    shutil.copy(data / "index.json", out / "index.json")
    write_csv(out / "index.csv", d["plugins"])
    return d


if __name__ == "__main__":
    d = build(*sys.argv[1:3])
    print(len(d["plugins"]), "plugins")
