"""Build the shareable Form Allow Picks site.

Pages:
- index.html: today's NFL + CBB slip (scan_venue_blend.py) and the running record
- history.html: daily profit calendar, cumulative units chart, daily units chart

Record comes from graded rows in brand/grade-ledger.csv.
Run daily by GitHub Actions (or locally) to update GitHub Pages.
"""
import calendar
import csv
import datetime
import html
import json
import os
import sys
from zoneinfo import ZoneInfo

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)

import scan_venue_blend as scan  # noqa: E402
import grade_props  # noqa: E402

OUT_INDEX = os.path.join(HERE, 'index.html')
OUT_TOMORROW = os.path.join(HERE, 'tomorrow.html')
OUT_HISTORY = os.path.join(HERE, 'history.html')
OUT_PROPS = os.path.join(HERE, 'props.html')
PROPS_LEDGER = os.path.join(HERE, 'brand', 'props-ledger.csv')
LEDGER_CSV = os.path.join(HERE, 'brand', 'grade-ledger.csv')
LIVE_PLAYS_JSON = os.path.join(HERE, 'data', 'live-plays.json')
TODAY_SLIP_JSON = os.path.join(HERE, 'data', 'today-slip.json')
TOMORROW_SLIP_JSON = os.path.join(HERE, 'data', 'tomorrow-slip.json')
TODAY_PROPS_JSON = os.path.join(HERE, 'data', 'today-props.json')
TOMORROW_PROPS_JSON = os.path.join(HERE, 'data', 'tomorrow-props.json')

GREEN = '#059669'
RED = '#dc2626'


def et_now():
    return datetime.datetime.now(ZoneInfo('America/New_York'))


def pnl_for(res, units, raw):
    if raw:
        try:
            return float(raw)
        except ValueError:
            pass
    if res == 'W':
        return units
    if res == 'L':
        return -units * 1.1
    return 0.0


def load_ledger_stats(path=LEDGER_CSV, today=None):
    today = today or et_now().date()
    cut7 = (today - datetime.timedelta(days=6)).isoformat()
    cut30 = (today - datetime.timedelta(days=29)).isoformat()
    blank = lambda: {'w': 0, 'l': 0, 'p': 0, 'pnl': 0.0, 'risk': 0.0}
    stats = {
        'w': 0, 'l': 0, 'p': 0, 'pnl': 0.0, 'risk': 0.0,
        'd7': blank(), 'd30': blank(),
        'best_7d': (0.0, '', ''),
        'by_sport': {}, 'recent': [], 'daily': {}, 'by_date': {},
    }
    if not os.path.exists(path):
        return stats
    graded = []
    with open(path, newline='') as f:
        for idx, r in enumerate(csv.DictReader(f)):
            res = (r.get('result') or '').strip().upper()
            if res not in ('W', 'L', 'P'):
                continue
            sp = (r.get('sport') or 'OTHER').strip()
            try:
                u = float(r.get('units') or 1.0)
            except ValueError:
                u = 1.0
            p_u = pnl_for(res, u, r.get('pnl_units'))
            date = (r.get('date') or '').strip()
            # Imported tracker rows store the wagered amount; card rows store the to-win amount
            if 'imported' in (r.get('notes') or ''):
                risk_u = u
            else:
                try:
                    o = int(str(r.get('odds') or '-110').strip())
                except ValueError:
                    o = -110
                risk_u = u if o > 0 else u * abs(o) / 100

            s = stats['by_sport'].setdefault(sp, blank())
            d = stats['daily'].setdefault(date, {'w': 0, 'l': 0, 'p': 0, 'pnl': 0.0})
            key = {'W': 'w', 'L': 'l', 'P': 'p'}[res]
            targets = [stats, s, d]
            if date >= cut7:
                targets.append(stats['d7'])
            if date >= cut30:
                targets.append(stats['d30'])
            for t in targets:
                t[key] += 1
                t['pnl'] += p_u
                if res != 'P' and 'risk' in t:
                    t['risk'] += risk_u
            item = {'date': date, 'idx': idx, 'sport': sp, 'play': r.get('play', ''), 'units': u, 'res': res, 'pnl': round(p_u, 2)}
            graded.append(item)
            stats['by_date'].setdefault(date, []).append(item)

    # Most units won in any rolling 7-day calendar window
    if stats['daily']:
        dates = sorted(datetime.date.fromisoformat(k) for k in stats['daily'] if k)
        d0, d1 = dates[0], dates[-1]
        best_val, best_a, best_b = None, '', ''
        cur_d = d0
        while cur_d <= d1:
            end_d = cur_d + datetime.timedelta(days=6)
            total = sum(
                rec['pnl'] for ds, rec in stats['daily'].items()
                if cur_d.isoformat() <= ds <= end_d.isoformat()
            )
            if best_val is None or total > best_val:
                best_val = total
                best_a = cur_d.strftime('%b %-d')
                best_b = min(end_d, d1).strftime('%b %-d')
            cur_d += datetime.timedelta(days=1)
        stats['best_7d'] = (best_val or 0.0, best_a, best_b)

    graded.sort(key=lambda x: (x['date'], x['idx']), reverse=True)
    stats['recent'] = graded[:25]
    return stats


def kickoff_et(iso):
    try:
        dt = datetime.datetime.fromisoformat(iso.replace('Z', '+00:00'))
        return dt.astimezone(ZoneInfo('America/Los_Angeles')).strftime('%a %-I:%M %p %Z')
    except Exception:
        return ''


def line_info(p):
    hs = p['hs']
    if hs < 0:
        fav, spread = p['hname'], abs(hs)
    elif hs > 0:
        fav, spread = p['aname'], hs
    else:
        return f"Pick'em · O/U {p['tot']:.1f}"
    return f"{fav} −{spread:g} · O/U {p['tot']:.1f}"


def unit_tier(u):
    if u >= 2:
        return 't2'
    if u >= 1.5:
        return 't15'
    if u >= 1:
        return 't1'
    return 't05'


BASE_CSS = """
  :root {
    --bg:#f5f4ef; --card:#fff; --text:#111827; --muted:#6b7280; --subtext:#374151;
    --border:#e5e7eb; --row-border:#f0efe9; --nav-bg:#e9e7df; --chip-bg:#f3f4f6;
    --pos:#059669; --neg:#dc2626; --day-bg:#f9fafb;
    --win-bg:#ecfdf5; --win-bd:#a7f3d0; --win-tx:#047857;
    --loss-bg:#fef2f2; --loss-bd:#fecaca; --loss-tx:#dc2626;
    --t15-bg:#eff6ff; --t15-bd:#bfdbfe; --t15-tx:#1d4ed8;
    --t1-bg:#fffbeb; --t1-bd:#fde68a; --t1-tx:#b45309;
    --t05-bg:#f3f4f6; --t05-bd:#e5e7eb; --t05-tx:#4b5563;
  }
  html[data-theme="dark"] {
    --bg:#0f1115; --card:#171a21; --text:#f3f4f6; --muted:#9ca3af; --subtext:#d1d5db;
    --border:#262b36; --row-border:#232833; --nav-bg:#1c2029; --chip-bg:#232834;
    --pos:#34d399; --neg:#f87171; --day-bg:#1c2029;
    --win-bg:#064e3b; --win-bd:#065f46; --win-tx:#6ee7b7;
    --loss-bg:#450a0a; --loss-bd:#7f1d1d; --loss-tx:#fca5a5;
    --t15-bg:#172554; --t15-bd:#1e3a8a; --t15-tx:#93c5fd;
    --t1-bg:#451a03; --t1-bd:#78350f; --t1-tx:#fcd34d;
    --t05-bg:#232834; --t05-bd:#323846; --t05-tx:#d1d5db;
  }
  * { box-sizing:border-box; }
  body { margin:0; background:var(--bg); color:var(--text); font-family:Inter,-apple-system,BlinkMacSystemFont,"Segoe UI",sans-serif; -webkit-font-smoothing:antialiased; }
  .wrap { max-width:760px; margin:0 auto; padding:18px 16px 56px; }
  .topbar { display:flex; gap:8px; align-items:center; margin-bottom:16px; }
  .nav { flex:1; display:flex; gap:6px; background:var(--nav-bg); padding:4px; border-radius:12px; }
  .nav a { flex:1; text-align:center; padding:9px 0; border-radius:9px; font-size:12px; font-weight:700; color:var(--muted); text-decoration:none; }
  .nav a.on { background:var(--card); color:var(--text); box-shadow:0 1px 2px rgba(0,0,0,.08); }
  .theme-btn { background:var(--nav-bg); color:var(--text); border:none; border-radius:12px; padding:11px 14px; font-size:12px; font-weight:700; cursor:pointer; white-space:nowrap; }
  .hdr { border-bottom:2px solid var(--text); padding-bottom:12px; margin-bottom:14px; }
  details.props { margin-top:16px; background:var(--card); border:1px solid var(--border); border-radius:12px; }
  details.props > summary { list-style:none; cursor:pointer; display:flex; justify-content:space-between; align-items:center; padding:12px 14px; font-size:12px; font-weight:800; letter-spacing:.06em; text-transform:uppercase; }
  details.props > summary::-webkit-details-marker { display:none; }
  details.props > summary .pc { color:var(--muted); font-weight:700; text-transform:none; letter-spacing:0; }
  details.props > summary .pc::after { content:'▾'; margin-left:8px; display:inline-block; transition:transform .15s; }
  details.props[open] > summary .pc::after { transform:rotate(180deg); }
  details.props .props-body { padding:0 10px 10px; }
  h1 { margin:0 0 4px; font-size:28px; font-weight:800; letter-spacing:-.02em; }
  .sub { font-size:12px; color:var(--muted); }
  .kpis { display:grid; grid-template-columns:repeat(3,1fr); gap:8px; margin:14px 0 8px; }
  .kpi { background:var(--card); border:1px solid var(--border); border-radius:10px; padding:10px 8px; text-align:center; }
  .kpi .l { font-size:10px; color:var(--muted); text-transform:uppercase; letter-spacing:.06em; font-weight:700; }
  .kpi .v { font-size:19px; font-weight:800; margin-top:3px; }
  .kpi .m { font-size:11px; color:var(--muted); margin-top:3px; font-weight:600; }
  .highlights { display:grid; grid-template-columns:repeat(2,1fr); gap:8px; margin:0 0 14px; }
  .hi { background:var(--card); border:1px solid var(--border); border-radius:10px; padding:9px 10px; display:flex; justify-content:space-between; align-items:center; gap:8px; }
  .hi .l { font-size:10px; color:var(--muted); text-transform:uppercase; letter-spacing:.06em; font-weight:700; }
  .hi .m { font-size:11px; color:var(--muted); margin-top:2px; }
  .hi .v { font-size:16px; font-weight:800; white-space:nowrap; }
  .pos { color:var(--pos); } .neg { color:var(--neg); }
  .sec { display:flex; justify-content:space-between; align-items:baseline; font-size:11px; font-weight:800; letter-spacing:.1em; color:var(--muted); margin:22px 0 8px; text-transform:uppercase; }
  .panel { background:var(--card); border:1px solid var(--border); border-radius:12px; padding:14px; margin-bottom:10px; }
  .empty { color:var(--muted); font-size:13px; padding:8px 2px; }
  .row { display:flex; justify-content:space-between; align-items:center; gap:10px; padding:8px 0; border-bottom:1px solid var(--row-border); font-size:13px; }
  .row:last-child { border-bottom:none; }
  .disclaimer { margin-top:22px; font-size:11px; color:var(--muted); text-align:center; line-height:1.6; }
  @media (max-width:560px) { h1 { font-size:24px; } .kpi .v { font-size:16px; } .highlights { grid-template-columns:1fr; } }
"""

INDEX_CSS = """
  .card { display:flex; gap:12px; background:var(--card); border:1px solid var(--border); border-radius:12px; padding:12px; margin-bottom:10px; box-shadow:0 1px 2px rgba(0,0,0,.03); }
  .u { flex:0 0 54px; height:54px; border-radius:10px; display:flex; flex-direction:column; align-items:center; justify-content:center; font-weight:800; font-size:18px; line-height:1; }
  .u small { font-size:9px; font-weight:700; letter-spacing:.1em; margin-top:3px; opacity:.8; }
  .t2 .u { background:var(--win-bg); color:var(--win-tx); border:1px solid var(--win-bd); }
  .t15 .u { background:var(--t15-bg); color:var(--t15-tx); border:1px solid var(--t15-bd); }
  .t1 .u { background:var(--t1-bg); color:var(--t1-tx); border:1px solid var(--t1-bd); }
  .t05 .u { background:var(--t05-bg); color:var(--t05-tx); border:1px solid var(--t05-bd); }
  .c { flex:1; min-width:0; }
  .top { font-size:11px; color:var(--muted); font-weight:600; }
  .title { font-size:15px; font-weight:800; margin:3px 0; line-height:1.35; }
  .pill-O, .pill-U, .pill-live { color:#fff; padding:1px 7px; border-radius:5px; font-size:12px; white-space:nowrap; }
  .pill-O { background:#059669; } .pill-U { background:#2563eb; } .pill-live { background:#dc2626; font-size:10px; font-weight:800; letter-spacing:.06em; vertical-align:1px; margin-right:5px; }
  .match { font-size:13px; font-weight:600; color:var(--subtext); }
  .stats { display:flex; gap:6px; flex-wrap:wrap; margin-top:7px; }
  .stats span { font-size:11px; background:var(--chip-bg); color:var(--subtext); padding:2px 7px; border-radius:6px; font-weight:600; }
  .note { font-size:11px; color:var(--muted); margin-top:6px; }
  .note b { color:var(--subtext); }
  .result { flex:0 0 96px; border-radius:10px; display:flex; flex-direction:column; align-items:center; justify-content:center; text-align:center; padding:6px 4px; }
  .result b { font-size:15px; font-weight:800; letter-spacing:.04em; line-height:1; }
  .result small { font-size:10px; font-weight:700; margin-top:4px; line-height:1.25; }
  .result-W { background:var(--win-bg); color:var(--win-tx); border:1px solid var(--win-bd); }
  .result-L { background:var(--loss-bg); color:var(--loss-tx); border:1px solid var(--loss-bd); }
  .result-P { background:var(--chip-bg); color:var(--muted); }
  .kill { border-color:var(--loss-bd); }
  .kill li { color:var(--neg); font-size:13px; margin-bottom:4px; }
  .kill ul { margin:0; padding-left:18px; }
  .res { width:24px; height:24px; border-radius:6px; display:inline-flex; align-items:center; justify-content:center; font-weight:800; font-size:12px; flex:0 0 24px; }
  .res-W { background:var(--win-bg); color:var(--win-tx); } .res-L { background:var(--loss-bg); color:var(--loss-tx); } .res-P { background:var(--chip-bg); color:var(--muted); }
  .rplay { flex:1; min-width:0; } .rplay small { display:block; color:var(--muted); font-size:11px; }
"""

HISTORY_CSS = """
  .cal-head { display:flex; justify-content:space-between; align-items:baseline; margin-bottom:8px; }
  .cal-head b { font-size:15px; }
  .cal-head span { font-size:12px; font-weight:700; }
  .cal { display:grid; grid-template-columns:repeat(7,1fr); gap:4px; }
  .dow { font-size:10px; font-weight:700; color:var(--muted); text-align:center; padding-bottom:2px; }
  .day { aspect-ratio:1/1; border-radius:8px; background:var(--day-bg); border:1px solid var(--row-border); padding:4px; display:flex; flex-direction:column; justify-content:space-between; min-width:0; }
  .day.blank { background:transparent; border:none; }
  .day .n { font-size:10px; font-weight:700; color:var(--muted); }
  .day .p { font-size:11px; font-weight:800; text-align:right; white-space:nowrap; }
  .day.win { background:var(--win-bg); border-color:var(--win-bd); } .day.win .p { color:var(--win-tx); }
  .day.loss { background:var(--loss-bg); border-color:var(--loss-bd); } .day.loss .p { color:var(--loss-tx); }
  .day.push { background:var(--chip-bg); } .day.push .p { color:var(--muted); }
  .day.today { outline:2px solid var(--text); outline-offset:-1px; }
  .day.has-plays { cursor:pointer; transition:transform .08s ease; }
  .day.has-plays:hover { transform:scale(1.03); }
  .day.selected { outline:2px solid #2563eb; outline-offset:-1px; }
  .day-detail { display:none; }
  .day-detail.open { display:block; }
  .dd-head { display:flex; justify-content:space-between; align-items:center; margin-bottom:8px; gap:8px; }
  .dd-head b { font-size:15px; }
  .dd-close { background:var(--chip-bg); color:var(--muted); border:none; border-radius:6px; padding:4px 9px; font-size:11px; font-weight:700; cursor:pointer; }
  .res { width:24px; height:24px; border-radius:6px; display:inline-flex; align-items:center; justify-content:center; font-weight:800; font-size:12px; flex:0 0 24px; }
  .res-W { background:var(--win-bg); color:var(--win-tx); } .res-L { background:var(--loss-bg); color:var(--loss-tx); } .res-P { background:var(--chip-bg); color:var(--muted); }
  .rplay { flex:1; min-width:0; } .rplay small { display:block; color:var(--muted); font-size:11px; }
  .chart svg { width:100%; height:auto; display:block; }
  .legend { display:flex; gap:12px; font-size:11px; color:var(--muted); margin-top:8px; }
  .legend i { display:inline-block; width:10px; height:10px; border-radius:3px; margin-right:4px; vertical-align:-1px; }
"""


def page(title, css, body):
    return f"""<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1,viewport-fit=cover">
<meta name="theme-color" content="#f5f4ef">
<title>{html.escape(title)}</title>
<script>(function(){{if(localStorage.getItem('fap-theme')==='dark')document.documentElement.setAttribute('data-theme','dark');}})();</script>
<link rel="preconnect" href="https://fonts.googleapis.com">
<link href="https://fonts.googleapis.com/css2?family=Inter:wght@400;600;700;800&display=swap" rel="stylesheet">
<style>{BASE_CSS}{css}</style>
</head>
<body>
<div class="wrap">
{body}
  <p class="disclaimer">Shop real lines before kickoff. Skip a play if the number moves past the card.<br>18+ · For entertainment only · Not financial advice</p>
</div>
<script>
(function(){{
  var btn = document.getElementById('theme-toggle');
  if(!btn) return;
  function sync(){{
    var dark = document.documentElement.getAttribute('data-theme') === 'dark';
    btn.textContent = dark ? 'Light' : 'Dark';
    var m = document.querySelector('meta[name="theme-color"]');
    if(m) m.setAttribute('content', dark ? '#0f1115' : '#f5f4ef');
  }}
  btn.addEventListener('click', function(){{
    var dark = document.documentElement.getAttribute('data-theme') === 'dark';
    if(dark){{ document.documentElement.removeAttribute('data-theme'); localStorage.setItem('fap-theme','light'); }}
    else {{ document.documentElement.setAttribute('data-theme','dark'); localStorage.setItem('fap-theme','dark'); }}
    sync();
  }});
  sync();
}})();
</script>
</body>
</html>
"""


def nav(active):
    tab = lambda href, label, key: f"<a href='{href}' class='{'on' if key == active else ''}'>{label}</a>"
    return f"<div class='topbar'><nav class='nav'>{tab('index.html', 'Today', 'today')}{tab('tomorrow.html', 'Tomorrow', 'tomorrow')}{tab('props.html', 'Props', 'props')}{tab('history.html', 'History', 'history')}</nav><button id='theme-toggle' class='theme-btn' type='button'>Dark</button></div>"


def kpis(stats):
    def tile(label, b, tid):
        w, l, pu = b['w'], b['l'], b['p']
        rec = f"{w}-{l}" + (f"-{pu}" if pu else '')
        win_pct = (100 * w / (w + l)) if (w + l) else 0.0
        roi = (100 * b['pnl'] / b['risk']) if b['risk'] else 0.0
        cls = 'pos' if b['pnl'] >= 0 else 'neg'
        return (
            f"<div class='kpi'><div class='l'>{label}</div>"
            f"<div class='v {cls}' id='kpi-{tid}-v'>{b['pnl']:+.2f}U</div>"
            f"<div class='m' id='kpi-{tid}-m'>{rec} · {win_pct:.0f}% · {roi:+.1f}%</div></div>"
        )

    b7_val, b7_a, b7_b = stats['best_7d']
    b7_range = f"{b7_a} – {b7_b}" if b7_a else '—'
    b7_cls = 'pos' if b7_val >= 0 else 'neg'
    graded_n = stats['w'] + stats['l'] + stats['p']
    avg_per_play = (stats['pnl'] / graded_n) if graded_n else 0.0
    avg_cls = 'pos' if avg_per_play >= 0 else 'neg'
    return f"""
  <div class="kpis">
    {tile('Last 7 Days', stats['d7'], 'd7')}
    {tile('Last 30 Days', stats['d30'], 'd30')}
    {tile('All Time', stats, 'all')}
  </div>
  <div class="highlights">
    <div class="hi"><div><div class="l">Avg Per Play</div><div class="m">All-time units per graded play</div></div><div class="v {avg_cls}" id="kpi-avg-v">{avg_per_play:+.2f}U</div></div>
    <div class="hi"><div><div class="l">Best 7-Day Run</div><div class="m">{b7_range}</div></div><div class="v {b7_cls}">{b7_val:+.2f}U</div></div>
  </div>"""


def render_play(p, result_row=None):
    if p.get('market') == 'SPREAD':
        subject = p.get('team_name') or p['team']
        pill = f"<span class='pill-U'>{p['line']:+g}</span>"
        stats = ''
    else:
        side_word = 'OVER' if p['side'] == 'O' else 'UNDER'
        subject = {'GAME': 'Game total', 'Q1GAME': '1Q game total', 'Q1TT': f"{p['team_name']} 1Q TT"}.get(p['market'], f"{p['team_name']} TT")
        pill = f"<span class='pill-{p['side']}'>{side_word} {p['line']:.1f}</span>"
        if p.get('market') in ('GAME', 'Q1GAME'):
            form_lbl, allow_lbl = 'Away games', 'Home games'
        elif p.get('team') == p.get('aab'):
            form_lbl, allow_lbl = 'Road form', 'Home allow'
        else:
            form_lbl, allow_lbl = 'Home form', 'Road allow'
        stats = (f"<div class='stats'><span>{form_lbl} {p['oh']}/{p['no']}</span>"
                 f"<span>{allow_lbl} {p['ah']}/{p['na']}</span>"
                 f"<span>Blend {p['blend']:.1f}</span><span>Gap {p['gap']:+.1f}</span></div>")
    h2h = (p.get('h2h_note') or '').removeprefix('H2H').strip()
    notes = [f"<b>H2H</b> {html.escape(h2h)}"] if h2h else []
    if p.get('form_vals') and p.get('allow_vals'):
        fmt = lambda vals: ', '.join(f"{v:g}" for v in vals)
        if p.get('market') in ('GAME', 'Q1GAME'):
            sample = f"Away totals {fmt(p['form_vals'])} · Home totals {fmt(p['allow_vals'])}"
        elif p.get('team') == p.get('aab'):
            sample = f"Road scores {fmt(p['form_vals'])} · Opponent home allowed {fmt(p['allow_vals'])}"
        else:
            sample = f"Home scores {fmt(p['form_vals'])} · Opponent road allowed {fmt(p['allow_vals'])}"
        notes.append(f"<b>Sample</b> {html.escape(sample)}")
    if p.get('overall_vals'):
        notes.append("<b>Last 6</b> " + html.escape(', '.join(f"{v:g}" for v in p['overall_vals'])))
    if p.get('wx'):
        notes.append(f"<b>Weather</b> {html.escape(p['wx'])}")
    if p.get('inj'):
        notes.append(f"<b>Injuries</b> {html.escape('; '.join(p['inj']))}")
    if str(p.get('market', '')).startswith('Q1'):
        price = f"{p['book']} {p['odds']:+d}" if p.get('odds') is not None else 'est. line, no book posted yet (bet only at -120 or better)'
        notes.append(f"<b>1Q line</b> {html.escape(price)}")
    if p.get('odds') is not None and p.get('market') == 'SPREAD':
        notes.append(f"<b>Price</b> {int(p['odds']):+d}")
    result_html = ''
    if result_row:
        res = result_row['res']
        word = {'W': 'WIN', 'L': 'LOSS', 'P': 'PUSH'}[res]
        score = result_row.get('score') or ''
        pnl = result_row['pnl']
        result_html = (
            f"<div class='result result-{res}'><b>{word}</b>"
            f"<small>{html.escape(score)}<br>{pnl:+.2f}U</small></div>"
        )
    attrs = (
        f" data-play=\"{html.escape(slip_play_key(p), quote=True)}\""
        f" data-matchup=\"{html.escape(p.get('matchup') or '', quote=True)}\""
        f" data-sport=\"{html.escape((p.get('sport') or '').upper(), quote=True)}\""
    )
    return f"""
  <div class="card {unit_tier(p['units'])}"{attrs}>
    <div class="u">{p['units']:g}U<small>UNITS</small></div>
    <div class="c">
      <div class="top">{html.escape(kickoff_et(p['iso']))} · {html.escape(line_info(p))}</div>
      <div class="title">{html.escape(subject)} {pill}</div>
      <div class="match">{html.escape(p['aname'])} @ {html.escape(p['hname'])}</div>
      {stats}
      <div class="note">{' · '.join(notes)}</div>
    </div>
    {result_html}
  </div>"""


def slip_play_key(p):
    if p.get('market') == 'GAME':
        return f"{p.get('matchup', '')} {p['side']}{p['line']:g}"
    if p.get('market') == 'Q1GAME':
        return f"{p.get('matchup', '')} 1Q {p['side']}{p['line']:g}"
    if p.get('market') == 'Q1TT':
        return f"{p['team']} 1Q TT {p['side']}{p['line']:g}"
    if p.get('market') == 'SPREAD':
        return f"{p['team']} {p['line']:+g}"
    return f"{p['team']} TT {p['side']}{p['line']:.1f}"


def load_today_results(date_iso):
    """Graded results for today's card, keyed by the ledger play string."""
    out = {}
    if not os.path.exists(LEDGER_CSV):
        return out
    with open(LEDGER_CSV, newline='') as f:
        for r in csv.DictReader(f):
            if (r.get('date') or '') != date_iso:
                continue
            res = (r.get('result') or '').strip().upper()
            if res not in ('W', 'L', 'P'):
                continue
            try:
                u = float(r.get('units') or 1)
            except ValueError:
                u = 1.0
            score = ''
            notes = r.get('notes') or ''
            if 'score ' in notes:
                score = notes.split('score ', 1)[1].split(';')[0].strip()
            out[r.get('play', '')] = {'res': res, 'pnl': pnl_for(res, u, r.get('pnl_units')), 'score': score}
    return out


def load_live_plays(date_iso):
    if not os.path.exists(LIVE_PLAYS_JSON):
        return []
    try:
        with open(LIVE_PLAYS_JSON) as f:
            plays = json.load(f)
    except Exception:
        return []
    return [p for p in plays if p.get('date') == date_iso]


def render_live_play(p, result_row=None):
    u = float(p.get('units') or 1.0)
    top_bits = [p.get('sport', ''), p.get('time_et', '')]
    if p.get('odds'):
        top_bits.append(f"Odds {p['odds']}")
    top = ' · '.join(b for b in top_bits if b)
    match = f"<div class='match'>{html.escape(p['matchup'])}</div>" if p.get('matchup') else ''
    note = f"<div class='note'>{html.escape(p['note'])}</div>" if p.get('note') else ''
    result_html = ''
    if result_row:
        res = result_row['res']
        word = {'W': 'WIN', 'L': 'LOSS', 'P': 'PUSH'}[res]
        score = result_row.get('score') or ''
        pnl = result_row['pnl']
        result_html = (
            f"<div class='result result-{res}'><b>{word}</b>"
            f"<small>{html.escape(score)}<br>{pnl:+.2f}U</small></div>"
        )
    attrs = (
        f" data-play=\"{html.escape(p.get('play') or '', quote=True)}\""
        f" data-matchup=\"{html.escape(p.get('matchup') or '', quote=True)}\""
        f" data-sport=\"{html.escape((p.get('sport') or '').upper(), quote=True)}\""
    )
    return f"""
  <div class="card {unit_tier(u)}"{attrs}>
    <div class="u">{u:g}U<small>UNITS</small></div>
    <div class="c">
      <div class="top">{html.escape(top)}</div>
      <div class="title">{'<span class="pill-live">LIVE</span>' if 'live' in (p.get('note') or '').lower() else ''}{html.escape(p.get('play', ''))}</div>
      {match}
      {note}
    </div>
    {result_html}
  </div>"""


def load_pending_today(date_iso):
    pending = []
    if os.path.exists(LEDGER_CSV):
        with open(LEDGER_CSV, newline='') as f:
            for r in csv.DictReader(f):
                if (r.get('date') or '').strip() == date_iso and (r.get('result') or '').strip().upper() not in ('W', 'L', 'P'):
                    pending.append({
                        'sport': (r.get('sport') or '').strip().upper(),
                        'matchup': (r.get('matchup') or '').strip(),
                        'play': (r.get('play') or '').strip(),
                        'market': (r.get('market') or '').strip().upper(),
                        'units': float(r.get('units') or 1.0),
                        'odds': int(str(r.get('odds') or '-110').strip() or '-110'),
                    })
    return pending


def watch_rows_for_card(date_iso, slip_nfl, slip_cbb, slip_cfb, live_plays):
    """Open card plays the page should follow live, even before the ledger catches up."""
    graded = load_today_results(date_iso)
    rows = []
    market_map = {'GAME': 'FG_GAME', 'Q1GAME': 'Q1_GAME', 'Q1TT': 'Q1_TT', 'SPREAD': 'SPREAD'}
    for plays in (slip_nfl, slip_cbb, slip_cfb):
        for p in plays or []:
            key = slip_play_key(p)
            if graded.get(key):
                continue
            odds = p.get('odds')
            rows.append({
                'sport': (p.get('sport') or '').strip().upper(),
                'matchup': (p.get('matchup') or '').strip(),
                'play': key,
                'market': market_map.get(p.get('market'), 'FG_TT'),
                'units': float(p.get('units') or 1.0),
                'odds': int(odds) if odds is not None else -110,
            })
    for p in live_plays or []:
        play = (p.get('play') or '').strip()
        if not play or graded.get(play) or graded.get(f'(Live) {play}'):
            continue
        try:
            odds = int(str(p.get('odds') or '-110').strip() or '-110')
        except ValueError:
            odds = -110
        rows.append({
            'sport': (p.get('sport') or '').strip().upper(),
            'matchup': (p.get('matchup') or '').strip(),
            'play': play,
            'market': 'LIVE',
            'units': float(p.get('units') or 1.0),
            'odds': odds,
        })
    return rows


def live_refresh_script(date_str, date_iso, stats, watch=None):
    pending = watch if watch is not None else load_pending_today(date_iso)
    today_rec = stats['daily'].get(date_iso) or {'w': 0, 'l': 0, 'p': 0, 'pnl': 0.0}
    pack = lambda b: {'w': b['w'], 'l': b['l'], 'p': b['p'], 'pnl': round(b['pnl'], 4), 'risk': round(b.get('risk', 0.0), 4)}
    base = {'today': pack(today_rec), 'd7': pack(stats['d7']), 'd30': pack(stats['d30']), 'all': pack(stats)}
    return f"""
<script>
(function(){{
  var pending = {json.dumps(pending)};
  var base = {json.dumps(base)};
  var dateIso = {json.dumps(date_iso)};
  if(!pending.length) return;
  var apis = {{
    NFL: 'https://site.api.espn.com/apis/site/v2/sports/football/nfl/scoreboard?dates={date_str}&limit=100',
    CBB: 'https://site.api.espn.com/apis/site/v2/sports/basketball/mens-college-basketball/scoreboard?dates={date_str}&groups=50&limit=400',
    CFB: 'https://site.api.espn.com/apis/site/v2/sports/football/college-football/scoreboard?dates={date_str}&groups=80&limit=200'
  }};
  var sports = Array.from(new Set(pending.map(function(p){{ return p.sport; }}).filter(function(s){{ return apis[s]; }})));
  function esc(s){{
    return String(s == null ? '' : s).replace(/[&<>"']/g, function(c){{
      return {{'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}}[c];
    }});
  }}
  function num(v){{
    var n = parseFloat(v);
    return isFinite(n) ? n : null;
  }}
  function q1Value(c){{
    var ls = c.linescores || [];
    if(!ls.length) return null;
    var first = ls[0];
    return num(first && first.value != null ? first.value : first);
  }}
  function h1Value(c){{
    var ls = c.linescores || [];
    if(ls.length < 2) return null;
    var q1 = num(ls[0] && ls[0].value != null ? ls[0].value : ls[0]);
    var q2 = num(ls[1] && ls[1].value != null ? ls[1].value : ls[1]);
    if(q1 == null || q2 == null) return null;
    return q1 + q2;
  }}
  function sideOf(game, token, q1, h1){{
    if(!token) return null;
    var hit = function(t){{
      return token === t.abbr || token === t.short || (t.name && t.name.indexOf(token) >= 0) || (t.short && t.short.indexOf(token) >= 0);
    }};
    var team = hit(game.away) ? game.away : (hit(game.home) ? game.home : null);
    if(!team) return null;
    if(h1) return team.h1;
    return q1 ? team.q1 : team.score;
  }}
  function gradePlay(row, game){{
    var play = (row.play || '').toUpperCase().replace(/^\\(LIVE\\)\\s*/, '');
    var market = (row.market || '').toUpperCase();
    var h1 = market.indexOf('H1') === 0 || /\\b1H\\b/.test(play);
    var q1 = !h1 && (market.indexOf('Q1') === 0 || /\\b1Q\\b/.test(play));
    if(h1 && game.away.h1 == null && game.home.h1 == null) return null;
    if(q1 && game.away.q1 == null && game.home.q1 == null) return null;
    var mtt = play.match(/\\b([A-Z0-9]+)\\s+(?:1Q\\s+|1H\\s+)?(?:TT\\s+)?([OU])\\s*(\\d+(?:\\.\\d+)?)/);
    var mgt = play.match(/\\b([OU])\\s*(\\d+(?:\\.\\d+)?)/);
    var msp = play.match(/\\b([A-Z0-9]+)\\s+([+-]\\d+(?:\\.\\d+)?)/);
    var val = null, line = null, side = null, label = '';
    if((market === 'FG_TT' || market === 'Q1_TT' || market === 'H1_TT' || play.indexOf('TT') >= 0) && mtt){{
      side = mtt[2]; line = parseFloat(mtt[3]);
      val = sideOf(game, mtt[1], q1, h1);
      label = mtt[1] + ' ' + (val == null ? '' : val);
    }} else if((market === 'FG_GAME' || market === 'GAME' || market === 'Q1_GAME' || market === 'LIVE') && mgt && play.indexOf('TT') < 0 && !msp){{
      side = mgt[1]; line = parseFloat(mgt[2]);
      var a = h1 ? game.away.h1 : (q1 ? game.away.q1 : game.away.score), h = h1 ? game.home.h1 : (q1 ? game.home.q1 : game.home.score);
      if(a == null || h == null) return null;
      val = a + h;
      label = game.away.abbr + ' ' + a + ', ' + game.home.abbr + ' ' + h + ' · ' + val;
    }} else if(msp && Math.abs(parseFloat(msp[2])) < 60){{
      var spread = parseFloat(msp[2]);
      var mine = null, theirs = null;
      if(msp[1] === game.away.abbr || msp[1] === game.away.short || game.away.name.indexOf(msp[1]) >= 0){{
        mine = game.away.score; theirs = game.home.score;
      }} else if(msp[1] === game.home.abbr || msp[1] === game.home.short || game.home.name.indexOf(msp[1]) >= 0){{
        mine = game.home.score; theirs = game.away.score;
      }} else return null;
      val = mine + spread - theirs;
      line = 0; side = 'O';
      label = game.away.abbr + ' ' + game.away.score + ', ' + game.home.abbr + ' ' + game.home.score;
    }} else if(mgt){{
      side = mgt[1]; line = parseFloat(mgt[2]);
      var aa = h1 ? game.away.h1 : (q1 ? game.away.q1 : game.away.score), hh = h1 ? game.home.h1 : (q1 ? game.home.q1 : game.home.score);
      if(aa == null || hh == null) return null;
      val = aa + hh;
      label = game.away.abbr + ' ' + aa + ', ' + game.home.abbr + ' ' + hh + ' · ' + val;
    }}
    if(val == null || line == null || !side) return null;
    var totalPlay = market !== 'SPREAD' && (market.indexOf('TT') >= 0 || market.indexOf('GAME') >= 0 || play.indexOf('TT') >= 0 || /\\b[OU]\\s*\\d/.test(play));
    if(totalPlay){{
      var sa = h1 ? game.away.h1 : (q1 ? game.away.q1 : game.away.score), sh = h1 ? game.home.h1 : (q1 ? game.home.q1 : game.home.score);
      if(sa != null && sh != null) label = (h1 ? '1H ' : '') + game.away.abbr + ' ' + sa + ', ' + game.home.abbr + ' ' + sh + ', total ' + (sa + sh);
    }}
    var res = val === line ? 'P' : ((side === 'O' && val > line) || (side === 'U' && val < line) ? 'W' : 'L');
    return {{ res: res, label: label, val: val }};
  }}
  function paint(row, game, graded){{
    var card = null;
    document.querySelectorAll('.card[data-play]').forEach(function(el){{
      if(!card && el.getAttribute('data-play') === row.play) card = el;
    }});
    if(!card || card.querySelector('.result-W, .result-L, .result-P')) return;
    var box = card.querySelector('[data-live-result]');
    if(!box){{
      box = document.createElement('div');
      box.setAttribute('data-live-result', '');
      card.appendChild(box);
    }}
    var word = graded.res === 'W' ? 'WIN' : (graded.res === 'L' ? 'LOSS' : 'PUSH');
    var riskU = row.odds > 0 ? row.units : row.units * Math.abs(row.odds) / 100;
    var pnl = graded.res === 'W' ? (row.odds > 0 ? row.units * row.odds / 100 : row.units) : (graded.res === 'L' ? -riskU : 0);
    box.className = 'result result-' + graded.res;
    box.innerHTML = '<b>' + word + '</b><small>' + esc(graded.label) + '<br>' + (pnl >= 0 ? '+' : '') + pnl.toFixed(2) + 'U</small>';
  }}
  function refresh(){{
    Promise.all(sports.map(function(sp){{
      return fetch(apis[sp] + '&_=' + Date.now()).then(function(r){{ return r.json(); }}).then(function(d){{ return [sp, d.events || []]; }}).catch(function(){{ return [sp, []]; }});
    }})).then(function(results){{
      var bySport = {{}};
      results.forEach(function(pair){{
        var games = [];
        pair[1].forEach(function(ev){{
          var comp = (ev.competitions || [{{}}])[0];
          var st = ((comp.status || {{}}).type) || {{}};
          var state = st.state || '';
          var final = !!(st.completed || state === 'post');
          var period = (comp.status || {{}}).period || 0;
          var detail = String(st.shortDetail || st.detail || st.name || '');
          if(!final && !(state === 'in' && period > 1)) return;
          var g = {{ detail: detail, final: final, period: period }};
          g.q1done = g.final || g.period > 1;
          g.h1done = g.final || g.period > 2 || /half/i.test(detail);
          (comp.competitors || []).forEach(function(c){{
            var t = c.team || {{}};
            g[c.homeAway] = {{
              abbr: (t.abbreviation || '').toUpperCase(),
              name: (t.displayName || '').toUpperCase(),
              short: (t.shortDisplayName || '').toUpperCase(),
              score: num(c.score),
              q1: q1Value(c),
              h1: h1Value(c)
            }};
          }});
          if(g.away && g.home && g.away.score != null && g.home.score != null) games.push(g);
        }});
        bySport[pair[0]] = games;
      }});
      var snap = JSON.parse(JSON.stringify(base));
      var newly = [];
      pending.forEach(function(row){{
        var m = (row.matchup || '').toUpperCase().match(/^\\s*([A-Z0-9.\\-& ]+?)\\s*@\\s*([A-Z0-9.\\-& ]+)\\s*$/);
        if(!m) return;
        var aq = m[1].trim(), hq = m[2].trim();
        var game = (bySport[row.sport] || []).find(function(g){{
          var awayHit = aq === g.away.abbr || aq === g.away.short || g.away.name.indexOf(aq) >= 0;
          var homeHit = hq === g.home.abbr || hq === g.home.short || g.home.name.indexOf(hq) >= 0;
          return awayHit && homeHit;
        }});
        if(!game) return;
        var graded = gradePlay(row, game);
        if(!graded) return;
        var q1 = (row.market || '').indexOf('Q1') === 0 || /\\b1Q\\b/.test(row.play || '');
        var h1 = (row.market || '').indexOf('H1') === 0 || /\\b1H\\b/.test(row.play || '');
        var settled = h1 ? game.h1done : (q1 ? game.q1done : game.final);
        if(!settled) return;
        paint(row, game, graded);
        var riskU = row.odds > 0 ? row.units : row.units * Math.abs(row.odds) / 100;
        var pnl = graded.res === 'W' ? (row.odds > 0 ? row.units * row.odds / 100 : row.units) : (graded.res === 'L' ? -riskU : 0);
        newly.push({{ date: dateIso, sport: row.sport, play: row.play, units: row.units, res: graded.res, pnl: Math.round(pnl * 100) / 100 }});
        ['today', 'd7', 'd30', 'all'].forEach(function(k){{
          var b = snap[k];
          if(graded.res === 'W') b.w++; else if(graded.res === 'L') b.l++; else b.p++;
          b.pnl += pnl;
          if(graded.res !== 'P') b.risk += riskU;
        }});
      }});
      function setKpi(tid, b){{
        var v = document.getElementById('kpi-' + tid + '-v'), m = document.getElementById('kpi-' + tid + '-m');
        if(v){{ v.textContent = (b.pnl >= 0 ? '+' : '') + b.pnl.toFixed(2) + 'U'; v.className = 'v ' + (b.pnl >= 0 ? 'pos' : 'neg'); }}
        if(m){{
          var rec = b.w + '-' + b.l + (b.p ? '-' + b.p : '');
          var wp = (b.w + b.l) ? Math.round(100 * b.w / (b.w + b.l)) : 0;
          var roi = b.risk ? (100 * b.pnl / b.risk).toFixed(1) : '0.0';
          m.textContent = rec + ' · ' + wp + '% · ' + (parseFloat(roi) >= 0 ? '+' : '') + roi + '%';
        }}
      }}
      setKpi('d7', snap.d7); setKpi('d30', snap.d30); setKpi('all', snap.all);
      var avgEl = document.getElementById('kpi-avg-v');
      if(avgEl){{
        var gn = snap.all.w + snap.all.l + snap.all.p, ap = gn ? snap.all.pnl / gn : 0;
        avgEl.textContent = (ap >= 0 ? '+' : '') + ap.toFixed(2) + 'U';
        avgEl.className = 'v ' + (ap >= 0 ? 'pos' : 'neg');
      }}
      var recEl = document.getElementById('today-rec'), pnlEl = document.getElementById('today-pnl');
      if(recEl) recEl.textContent = snap.today.w + '-' + snap.today.l + (snap.today.p ? '-' + snap.today.p : '');
      if(pnlEl){{ pnlEl.textContent = (snap.today.pnl >= 0 ? '+' : '') + snap.today.pnl.toFixed(2) + 'U'; pnlEl.className = snap.today.pnl >= 0 ? 'pos' : 'neg'; }}
      var calCell = document.querySelector('.day.today');
      if(calCell && newly.length){{
        calCell.classList.remove('win', 'loss', 'push');
        calCell.classList.add(snap.today.pnl > 0 ? 'win' : (snap.today.pnl < 0 ? 'loss' : 'push'), 'has-plays');
        calCell.setAttribute('data-date', dateIso);
        var pEl = calCell.querySelector('.p');
        if(pEl) pEl.textContent = (snap.today.pnl >= 0 ? '+' : '') + snap.today.pnl.toFixed(1);
      }}
      if(window.__byDate){{
        var kept = (window.__byDate[dateIso] || []).filter(function(g){{
          return !newly.some(function(n){{ return n.play === g.play; }});
        }});
        window.__byDate[dateIso] = kept.concat(newly);
      }}
    }});
  }}
  refresh();
  setInterval(refresh, 20000);
  document.addEventListener('visibilitychange', function(){{ if(!document.hidden) refresh(); }});
}})();
</script>"""


def render_prop_play(p):
    side_word = 'OVER' if p['side'] == 'O' else 'UNDER'
    vs_pos = f" vs {html.escape(p['pos_grp'])}" if p.get('pos_grp') and p['pos_grp'] != 'ALL' else ''
    allow = f"Allow #{p['def_rank']}/{p.get('def_n', 32)}{vs_pos} ({p['def_allowed']:g} {html.escape(p.get('def_label', ''))}/g)"
    stats = f"<span>Form {p['oh']}/{p['no']} (avg {p['avg']:g})</span><span>{allow}</span><span>Proj {p['proj']:.1f}</span><span>Gap {p['gap']:+.1f}</span>"
    book = f" · {p['book']}" if p.get('book') else ''
    if p.get('odds') is not None:
        book += f" {int(p['odds']):+d}"
    notes = []
    if p.get('h2h_note'):
        h2h = p['h2h_note'].removeprefix('H2H').strip()
        games = f" ({', '.join(p['h2h'])})" if p.get('h2h') else ''
        notes.append(f"<b>H2H</b> {html.escape(h2h + games)}")
    if p.get('inj_notes'):
        notes.append(f"<b>Injuries</b> {html.escape('; '.join(p['inj_notes']))}")
    note_html = f"<div class='note'>{' · '.join(notes)}</div>" if notes else ''
    # Props run on a half-size scale (0.25U-1U), so color them by their place on that scale
    return f"""
  <div class="card {unit_tier(p['units'] * 2)}">
    <div class="u">{p['units']:g}U<small>UNITS</small></div>
    <div class="c">
      <div class="top">{html.escape(kickoff_et(p['iso']))} · {html.escape(p.get('pos', ''))}{html.escape(book)}</div>
      <div class="title">{html.escape(p['player'])} <span class="pill-{p['side']}">{side_word} {p['line']:g} {html.escape(p['market'])}</span></div>
      <div class="match">{html.escape(p['aname'])} @ {html.escape(p['hname'])}</div>
      <div class="stats">{stats}</div>
      {note_html}
    </div>
  </div>"""


def props_dropdown(props_data):
    """Collapsible Player Props section shown under the main card on Today / Tomorrow."""
    if not props_data:
        return ''
    plays = props_data.get('plays') or []
    status = props_data.get('status') or 'no_games'
    sport_status = props_data.get('sport_status') or {}
    empty_msg = {
        'no_games': 'No games on this slate.',
        'no_lines': 'No prop lines posted yet.',
        'ok': 'No props passed the filter.',
    }
    if status == 'missing_key':
        inner = "<div class='panel'><div class='empty'>Add the <code>ODDS_API_KEY</code> secret to enable player props.</div></div>"
    else:
        inner = ''
        for sport, title in (('NFL', 'NFL Props'), ('CFB', 'College Football Props')):
            sp = [p for p in plays if p.get('sport', 'NFL') == sport]
            if sp:
                total_u = sum(float(p.get('units') or 0) for p in sp)
                inner += f"<div class='sec'><span>{title}</span><span>{len(sp)} plays · {total_u:g}U</span></div>" + ''.join(render_prop_play(p) for p in sp)
            else:
                msg = empty_msg.get(sport_status.get(sport, status), empty_msg['no_games'])
                inner += f"<div class='sec'><span>{title}</span></div><div class='panel'><div class='empty'>{msg}</div></div>"
        kills = ''.join(f"<li>{html.escape(k)}</li>" for k in props_data.get('killed') or [])
        if kills:
            inner += f"<div class='sec'><span>Prop injury kills</span></div><div class='panel kill'><ul>{kills}</ul></div>"
    total_u = sum(float(p.get('units') or 0) for p in plays)
    count = f"{len(plays)} plays · {total_u:g}U" if plays else 'none today'
    return (f"<details class='props'><summary><span>Player Props</span><span class='pc'>{count}</span></summary>"
            f"<div class='props-body'><div class='sub' style='margin:2px 4px 6px'>Form L6 + defense rank vs position · unders-first · 0.25U–1U · skips props worse than -120</div>{inner}</div></details>")


def build_tomorrow(date_str, updated_str, slip_nfl, slip_cbb, slip_cfb, killed, ready=True, props_data=None):
    d = datetime.date(int(date_str[:4]), int(date_str[4:6]), int(date_str[6:]))
    total_u = sum(p['units'] for p in slip_nfl + slip_cbb + slip_cfb)
    n_plays = len(slip_nfl) + len(slip_cbb) + len(slip_cfb)
    by_units = lambda x: (-x['units'], -x['gap'])

    def section(title, plays, empty):
        body = ''.join(render_play(p) for p in sorted(plays, key=by_units)) or f"<div class='empty'>{empty}</div>"
        units = sum(p['units'] for p in plays)
        return f"<div class='sec'><span>{title}</span><span>{len(plays)} plays · {units:g}U</span></div>{body}"

    if not ready:
        content = "<div class='panel'><div class='empty'>Tomorrow's early card posts automatically at 2:00 PM PST.</div></div>"
        sub = f"Updated {html.escape(updated_str)} · Early look posts at 2:00 PM PST"
    else:
        kills = ''.join(f"<li>{html.escape(k)}</li>" for k in killed)
        kill_block = f"<div class='sec'><span>Hard kills</span></div><div class='panel kill'><ul>{kills}</ul></div>" if kills else ''
        content = (
            f"{section('NFL', slip_nfl, 'No qualifying NFL plays for tomorrow.')}"
            f"{section('College Basketball', slip_cbb, 'No qualifying college basketball plays for tomorrow.')}"
            f"{section('College Football', slip_cfb, 'No qualifying college football game totals for tomorrow.')}"
            f"{kill_block}"
        )
        sub = f"Updated {html.escape(updated_str)} · {n_plays} plays · {total_u:g}U early look (lines may move)"
    content += props_dropdown(props_data)

    body = f"""
  {nav('tomorrow')}
  <header class="hdr">
    <h1>{d.strftime('%A, %B %-d')}</h1>
    <div class="sub">{sub}</div>
  </header>
  {content}"""
    return page(f"Form Allow Picks · Tomorrow ({d.strftime('%b %-d')})", INDEX_CSS, body)


def build_index(date_str, updated_str, slip_nfl, slip_cbb, slip_cfb, killed, stats, live_plays=None, pending=False, props_data=None):
    live_plays = live_plays or []
    d = datetime.date(int(date_str[:4]), int(date_str[4:6]), int(date_str[6:]))
    date_iso = d.isoformat()
    total_u = sum(p['units'] for p in slip_nfl + slip_cbb + slip_cfb) + sum(float(p.get('units') or 0) for p in live_plays)
    n_plays = len(slip_nfl) + len(slip_cbb) + len(slip_cfb) + len(live_plays)
    by_units = lambda x: (-x['units'], -x['gap'])

    today_rec = stats['daily'].get(date_iso) or {'w': 0, 'l': 0, 'p': 0, 'pnl': 0.0}
    t_rec = f"{today_rec['w']}-{today_rec['l']}" + (f"-{today_rec['p']}" if today_rec['p'] else '')
    t_cls = 'pos' if today_rec['pnl'] >= 0 else 'neg'
    today_block = (
        f"<div class='sec'><span>Today's results</span></div>"
        f"<div class='panel' id='today-results'>"
        f"<div class='row' style='border-bottom:none'><span>Record</span><b id='today-rec'>{t_rec}</b></div>"
        f"<div class='row' style='border-bottom:none'><span>Units</span><b id='today-pnl' class='{t_cls}'>{today_rec['pnl']:+.2f}U</b></div>"
        f"</div>"
    )

    today_results = load_today_results(date_iso)
    live_grade_js = live_refresh_script(
        date_str, date_iso, stats,
        watch_rows_for_card(date_iso, slip_nfl, slip_cbb, slip_cfb, live_plays),
    )

    def section(title, sp, plays, empty):
        body = ''.join(render_play(p, today_results.get(slip_play_key(p))) for p in sorted(plays, key=by_units)) or f"<div class='empty'>{empty}</div>"
        units = sum(p['units'] for p in plays)
        return f"<div class='sec'><span>{title}</span><span>{len(plays)} plays · {units:g}U</span></div>{body}"

    live_block = ''
    if live_plays:
        lu = sum(float(p.get('units') or 0) for p in live_plays)
        def live_result(p):
            play = p.get('play') or ''
            return today_results.get(play) or today_results.get(f"(Live) {play}")
        lbody = ''.join(render_live_play(p, live_result(p)) for p in reversed(live_plays))
        label = 'Live Plays' if all('live' in (p.get('note') or '').lower() for p in live_plays) else 'User plays'
        live_block = f"<div class='sec'><span>{label}</span><span>{len(live_plays)} plays · {lu:g}U</span></div>{lbody}"

    kills = ''.join(f"<li>{html.escape(k)}</li>" for k in killed)
    kill_block = f"<div class='sec'><span>Hard kills</span></div><div class='panel kill'><ul>{kills}</ul></div>" if kills else ''

    recent = ''.join(
        f"<div class='row'><span class='res res-{g['res']}'>{g['res']}</span>"
        f"<span class='rplay'>{html.escape(g['play'])}<small>{html.escape(g['date'])} · {html.escape(g['sport'])} · {g['units']:g}U</small></span>"
        f"<span class='{'pos' if g['pnl'] >= 0 else 'neg'}'>{g['pnl']:+.2f}U</span></div>"
        for g in stats['recent'][:10]
    ) or "<div class='empty'>Graded plays will show up here.</div>"

    if pending:
        sections_block = "<div class='panel'><div class='empty'>Today's card locks at 6:00 AM PST. Live plays and results post here as they come in.</div></div>"
    else:
        sections_block = (
            section('NFL', 'NFL', slip_nfl, 'No qualifying NFL plays today.')
            + section('College Basketball', 'CBB', slip_cbb, 'No qualifying college basketball plays today.')
            + section('College Football', 'CFB', slip_cfb, 'No qualifying college football game totals today.')
            + kill_block
        )

    body = f"""
  {nav('today')}
  <header class="hdr">
    <h1>{d.strftime('%A, %B %-d')}</h1>
    <div class="sub">Updated {html.escape(updated_str)} · {n_plays} plays · {total_u:g}U total exposure</div>
  </header>
  {kpis(stats)}
  {today_block}
  {live_block}
  {sections_block}
  {props_dropdown(props_data)}
  <div class="sec"><span>Recent results</span></div>
  <div class="panel">{recent}</div>
  {live_grade_js}"""
    return page(f"Form Allow Picks · {d.strftime('%b %-d')}", INDEX_CSS, body)


def month_calendar(year, month, daily, today):
    cal = calendar.Calendar(firstweekday=6)
    cells = [f"<div class='dow'>{d}</div>" for d in ('S', 'M', 'T', 'W', 'T', 'F', 'S')]
    month_pnl = 0.0
    for day in cal.itermonthdates(year, month):
        if day.month != month:
            cells.append("<div class='day blank'></div>")
            continue
        rec = daily.get(day.isoformat())
        cls, pnl_txt, attr = '', '', ''
        if rec and (rec['w'] or rec['l'] or rec['p']):
            month_pnl += rec['pnl']
            cls = ('win' if rec['pnl'] > 0 else ('loss' if rec['pnl'] < 0 else 'push')) + ' has-plays'
            pnl_txt = f"{rec['pnl']:+.1f}"
            attr = f" data-date='{day.isoformat()}'"
        if day == today:
            cls += ' today'
        cells.append(f"<div class='day {cls}'{attr}><span class='n'>{day.day}</span><span class='p'>{pnl_txt}</span></div>")
    mcls = 'pos' if month_pnl >= 0 else 'neg'
    title = datetime.date(year, month, 1).strftime('%B %Y')
    return f"""
  <div class="panel">
    <div class="cal-head"><b>{title}</b><span class="{mcls}">{month_pnl:+.2f}U</span></div>
    <div class="cal">{''.join(cells)}</div>
  </div>"""


def cumulative_chart(days):
    w, h, pad = 640, 220, 32
    if not days:
        return "<div class='empty'>The chart fills in once plays are graded.</div>"
    running, pts = 0.0, []
    for ds, rec in days:
        running += rec['pnl']
        pts.append((ds, round(running, 2), round(rec['pnl'], 2)))
    series = [0.0] + [p[1] for p in pts]
    lo, hi = min(series), max(series)
    if hi - lo < 1:
        hi, lo = hi + 0.5, lo - 0.5
    sx = lambda i: pad + i * (w - 2 * pad) / max(1, len(series) - 1)
    sy = lambda v: h - pad - (v - lo) * (h - 2 * pad) / (hi - lo)
    path = ' '.join(f"{'M' if i == 0 else 'L'}{sx(i):.1f},{sy(v):.1f}" for i, v in enumerate(series))
    area = f"{path} L{sx(len(series) - 1):.1f},{sy(0):.1f} L{sx(0):.1f},{sy(0):.1f} Z"
    color = GREEN if series[-1] >= 0 else RED
    dots = ''.join(f"<circle cx='{sx(i):.1f}' cy='{sy(v):.1f}' r='3' fill='{color}'/>" for i, v in enumerate(series) if i)
    node_data = [{'x': round(sx(i + 1), 1), 'y': round(sy(val), 1), 'd': ds, 'v': val, 'day': dpnl} for i, (ds, val, dpnl) in enumerate(pts)]
    first, last = days[0][0][5:], days[-1][0][5:]
    return f"""<svg id="cum-svg" viewBox="0 0 {w} {h}" role="img" aria-label="Cumulative units" style="touch-action:none;cursor:crosshair">
      <line x1="{pad}" x2="{w - pad}" y1="{sy(0):.1f}" y2="{sy(0):.1f}" stroke="#d1d5db" stroke-dasharray="4 4"/>
      <path d="{area}" fill="{color}" opacity="0.10"/>
      <path d="{path}" fill="none" stroke="{color}" stroke-width="2.5" stroke-linejoin="round"/>
      {dots}
      <text x="{pad}" y="{h - 8}" font-size="11" fill="#6b7280">{first}</text>
      <text x="{w - pad}" y="{h - 8}" font-size="11" fill="#6b7280" text-anchor="end">{last}</text>
      <text x="{w - pad}" y="{sy(series[-1]) - 8:.1f}" font-size="13" font-weight="800" fill="{color}" text-anchor="end">{series[-1]:+.2f}U</text>
      <text x="4" y="{sy(0) + 4:.1f}" font-size="10" fill="#9ca3af">0</text>
      <g id="cum-hover" style="display:none;pointer-events:none">
        <line id="cum-vline" y2="{h - pad}" stroke="#9ca3af" stroke-width="1.2" stroke-dasharray="3 3"/>
        <circle id="cum-dot" r="5" fill="{color}" stroke="#fff" stroke-width="2"/>
        <rect id="cum-box" rx="6" height="34" fill="#111827" opacity="0.92"/>
        <text id="cum-t1" font-size="11" font-weight="800" fill="#fff"></text>
        <text id="cum-t2" font-size="10" fill="#d1d5db"></text>
      </g>
    </svg>
    <script>
    (function(){{
      var svg = document.getElementById('cum-svg');
      var g = document.getElementById('cum-hover');
      var vline = document.getElementById('cum-vline');
      var dot = document.getElementById('cum-dot');
      var box = document.getElementById('cum-box');
      var t1 = document.getElementById('cum-t1');
      var t2 = document.getElementById('cum-t2');
      var pts = {json.dumps(node_data)};
      if(!svg || !pts.length) return;
      function show(clientX){{
        var rect = svg.getBoundingClientRect();
        var x = (clientX - rect.left) * ({w} / rect.width);
        var best = pts[0], bestDist = Math.abs(x - pts[0].x);
        for(var i = 1; i < pts.length; i++){{
          var d = Math.abs(x - pts[i].x);
          if(d < bestDist){{ best = pts[i]; bestDist = d; }}
        }}
        vline.setAttribute('x1', best.x); vline.setAttribute('x2', best.x); vline.setAttribute('y1', best.y);
        dot.setAttribute('cx', best.x); dot.setAttribute('cy', best.y);
        var s1 = (best.v >= 0 ? '+' : '') + best.v.toFixed(2) + 'U';
        var s2 = best.d + ' (' + (best.day >= 0 ? '+' : '') + best.day.toFixed(2) + 'U)';
        t1.textContent = s1; t2.textContent = s2;
        var bw = Math.max(118, s2.length * 6.2 + 16);
        var bx = best.x + 10;
        if(bx + bw > {w} - 6) bx = best.x - bw - 10;
        var by = Math.max(6, Math.min({h - pad - 38}, best.y - 18));
        box.setAttribute('x', bx); box.setAttribute('y', by); box.setAttribute('width', bw);
        t1.setAttribute('x', bx + 8); t1.setAttribute('y', by + 14);
        t2.setAttribute('x', bx + 8); t2.setAttribute('y', by + 27);
        g.style.display = 'block';
      }}
      function hide(){{ g.style.display = 'none'; }}
      svg.addEventListener('mousemove', function(e){{ show(e.clientX); }});
      svg.addEventListener('mouseleave', hide);
      svg.addEventListener('touchstart', function(e){{ if(e.touches[0]) show(e.touches[0].clientX); }}, {{passive:true}});
      svg.addEventListener('touchmove', function(e){{ if(e.touches[0]) show(e.touches[0].clientX); }}, {{passive:true}});
      svg.addEventListener('touchend', hide);
    }})();
    </script>"""


def daily_bars(days):
    w, h, pad = 640, 200, 28
    if not days:
        return "<div class='empty'>The chart fills in once plays are graded.</div>"
    vals = [rec['pnl'] for _, rec in days]
    m = max(1.0, max(abs(v) for v in vals))
    zero = h / 2
    bw = (w - 2 * pad) / len(vals)
    bars = []
    for i, v in enumerate(vals):
        bh = abs(v) / m * (h / 2 - pad)
        y = zero - bh if v >= 0 else zero
        x = pad + i * bw + bw * 0.15
        bars.append(f"<rect x='{x:.1f}' y='{y:.1f}' width='{bw * 0.7:.1f}' height='{max(1, bh):.1f}' rx='3' fill='{GREEN if v >= 0 else RED}'/>")
    first, last = days[0][0][5:], days[-1][0][5:]
    return f"""<svg viewBox="0 0 {w} {h}" role="img" aria-label="Daily units">
      <line x1="{pad}" x2="{w - pad}" y1="{zero}" y2="{zero}" stroke="#d1d5db"/>
      {''.join(bars)}
      <text x="{pad}" y="{h - 6}" font-size="11" fill="#6b7280">{first}</text>
      <text x="{w - pad}" y="{h - 6}" font-size="11" fill="#6b7280" text-anchor="end">{last}</text>
    </svg>"""


def build_history(updated_str, stats, today):
    daily = {k: v for k, v in stats['daily'].items() if k}
    days = sorted(daily.items())
    cutoff_30 = (today - datetime.timedelta(days=29)).isoformat()
    days_30 = [(k, v) for k, v in days if k >= cutoff_30]
    months = sorted({(int(k[:4]), int(k[5:7])) for k in daily} | {(today.year, today.month)}, reverse=True)[:1]
    calendars = ''.join(month_calendar(y, m, daily, today) for y, m in months)

    win_days = sum(1 for _, r in days if r['pnl'] > 0)
    loss_days = sum(1 for _, r in days if r['pnl'] < 0)
    best = max(days, key=lambda x: x[1]['pnl']) if days else None
    worst = min(days, key=lambda x: x[1]['pnl']) if days else None
    day_rows = ''
    if days:
        day_rows = (
            f"<div class='row'><span>Winning days</span><b class='pos'>{win_days}</b></div>"
            f"<div class='row'><span>Losing days</span><b class='neg'>{loss_days}</b></div>"
            f"<div class='row'><span>Best day</span><b class='pos'>{best[0]} · {best[1]['pnl']:+.2f}U</b></div>"
            f"<div class='row'><span>Worst day</span><b class='neg'>{worst[0]} · {worst[1]['pnl']:+.2f}U</b></div>"
        )
    sport_rows = ''.join(
        f"<div class='row'><b>{html.escape(sp)}</b><span>{s['w']}-{s['l']}</span>"
        f"<b class='{'pos' if s['pnl'] >= 0 else 'neg'}'>{s['pnl']:+.2f}U</b></div>"
        for sp, s in sorted(stats['by_sport'].items())
    )
    summary = (day_rows + sport_rows) or "<div class='empty'>No graded days yet. The tally started fresh on Dec 20.</div>"

    body = f"""
  {nav('history')}
  <header class="hdr">
    <h1>History</h1>
    <div class="sub">Updated {html.escape(updated_str)} · Daily units won or lost</div>
  </header>
  {kpis(stats)}
  <div class="sec"><span>Cumulative units</span><span>Last 30 days</span></div>
  <div class="panel chart">{cumulative_chart(days_30)}</div>
  <div class="sec"><span>Calendar</span><span>Tap a day for plays</span></div>
  {calendars}
  <div class="legend"><span><i style="background:#a7f3d0"></i>Up day</span><span><i style="background:#fecaca"></i>Down day</span><span><i style="background:#fff;outline:2px solid #111827"></i>Today</span></div>
  <div class="panel day-detail" id="day-detail">
    <div class="dd-head"><div><b id="dd-title"></b> <span id="dd-meta" style="font-size:12px;font-weight:700;margin-left:6px"></span></div><button type="button" class="dd-close" id="dd-close">Close</button></div>
    <div id="dd-rows"></div>
  </div>
  <div class="sec"><span>Summary</span></div>
  <div class="panel">{summary}</div>
  <div class="sec"><span>Daily units</span><span>Last 30 days</span></div>
  <div class="panel chart">{daily_bars(days_30)}</div>
  <script>
  (function(){{
    window.__byDate = {json.dumps(stats['by_date'])};
    var byDate = window.__byDate;
    var panel = document.getElementById('day-detail');
    var title = document.getElementById('dd-title');
    var meta = document.getElementById('dd-meta');
    var rows = document.getElementById('dd-rows');
    var closeBtn = document.getElementById('dd-close');
    var activeDate = null;
    function esc(s){{ return String(s).replace(/[&<>"]/g, function(c){{ return ({{'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;'}})[c]; }}); }}
    function close(){{
      activeDate = null;
      panel.classList.remove('open');
      document.querySelectorAll('.day.selected').forEach(function(el){{ el.classList.remove('selected'); }});
    }}
    closeBtn.addEventListener('click', close);
    document.querySelectorAll('.day[data-date]').forEach(function(el){{
      el.addEventListener('click', function(){{
        var d = el.getAttribute('data-date');
        if(d === activeDate){{ close(); return; }}
        var plays = byDate[d] || [];
        if(!plays.length) return;
        activeDate = d;
        document.querySelectorAll('.day.selected').forEach(function(x){{ x.classList.remove('selected'); }});
        el.classList.add('selected');
        var w = 0, l = 0, p = 0, pnl = 0;
        plays.forEach(function(g){{ if(g.res==='W') w++; else if(g.res==='L') l++; else p++; pnl += g.pnl; }});
        title.textContent = d;
        meta.textContent = w + '-' + l + (p ? '-' + p : '') + ' · ' + (pnl >= 0 ? '+' : '') + pnl.toFixed(2) + 'U';
        meta.className = pnl >= 0 ? 'pos' : 'neg';
        var groups = {{}};
        plays.forEach(function(g){{
          var sp = g.sport || 'OTHER';
          (groups[sp] = groups[sp] || []).push(g);
        }});
        rows.innerHTML = Object.keys(groups).sort().map(function(sp){{
          var list = groups[sp].slice().sort(function(a, b){{ return (b.units || 0) - (a.units || 0); }});
          var sw = 0, sl = 0, spu = 0, spnl = 0;
          list.forEach(function(g){{ if(g.res==='W') sw++; else if(g.res==='L') sl++; else spu++; spnl += g.pnl; }});
          var scls = spnl >= 0 ? 'pos' : 'neg';
          var hdr = "<div class='sec' style='margin:12px 0 4px'><span>" + esc(sp) + "</span><span class='" + scls + "'>" + sw + "-" + sl + (spu ? "-" + spu : "") + " · " + (spnl >= 0 ? "+" : "") + spnl.toFixed(2) + "U</span></div>";
          var items = list.map(function(g){{
            var cls = g.pnl >= 0 ? 'pos' : 'neg';
            var ptxt = (g.pnl >= 0 ? '+' : '') + g.pnl.toFixed(2) + 'U';
            return "<div class='row'><span class='res res-" + g.res + "'>" + g.res + "</span>"
              + "<span class='rplay'>" + esc(g.play) + "<small>" + g.units + "U</small></span>"
              + "<b class='" + cls + "'>" + ptxt + "</b></div>";
          }}).join('');
          return hdr + items;
        }}).join('');
        panel.classList.add('open');
        panel.scrollIntoView({{ behavior: 'smooth', block: 'nearest' }});
      }});
    }});
  }})();
  </script>
  {live_refresh_script(today.strftime('%Y%m%d'), today.isoformat(), stats)}"""
    return page('Form Allow Picks · History', HISTORY_CSS, body)


LEDGER_FIELDS = ['date', 'sport', 'matchup', 'play', 'market', 'units', 'odds', 'result', 'pnl_units', 'h2h_note', 'notes']


def append_slip_to_ledger(date_iso, slip_nfl, slip_cbb, slip_cfb=()):
    existing = set()
    if os.path.exists(LEDGER_CSV):
        with open(LEDGER_CSV, newline='') as f:
            for r in csv.DictReader(f):
                existing.add((r.get('date', ''), r.get('sport', ''), r.get('matchup', ''), r.get('play', '')))

    to_add = []
    for sp, plays in (('NFL', slip_nfl), ('CBB', slip_cbb), ('CFB', slip_cfb)):
        for p in plays:
            matchup = p.get('matchup', '')  # e.g. "TAR @ STET" (ESPN abbreviations, graded by auto_grade.py)
            if p.get('market') == 'GAME':
                play = f"{matchup} {p['side']}{p['line']:g}"
                market = 'FG_GAME'
            elif p.get('market') == 'Q1GAME':
                play = f"{matchup} 1Q {p['side']}{p['line']:g}"
                market = 'Q1_GAME'
            elif p.get('market') == 'Q1TT':
                play = f"{p['team']} 1Q TT {p['side']}{p['line']:g}"
                market = 'Q1_TT'
            elif p.get('market') == 'SPREAD':
                play = f"{p['team']} {p['line']:+g}"
                market = 'SPREAD'
            else:
                play = f"{p['team']} TT {p['side']}{p['line']:.1f}"
                market = 'FG_TT'
            key = (date_iso, sp, matchup, play)
            if key in existing:
                continue
            existing.add(key)
            to_add.append({
                'date': date_iso,
                'sport': sp,
                'matchup': matchup,
                'play': play,
                'market': market,
                'units': f"{p['units']:g}",
                'odds': f"{p['odds']:+d}" if p.get('odds') is not None else '-110',
                'result': '',
                'pnl_units': '',
                'h2h_note': p.get('h2h_note', ''),
                'notes': f"{p['oh']}/{p['no']}+{p['ah']}/{p['na']}; blend {p['blend']:.1f} gap {p['gap']:+.1f}",
            })

    if not to_add:
        return
    file_exists = os.path.exists(LEDGER_CSV)
    with open(LEDGER_CSV, 'a', newline='') as f:
        w = csv.DictWriter(f, fieldnames=LEDGER_FIELDS)
        if not file_exists:
            w.writeheader()
        w.writerows(to_add)


def load_props(path, date_str):
    if not os.path.exists(path):
        return None
    try:
        pd = json.load(open(path))
    except Exception:
        return None
    return pd if pd.get('date') == date_str else None


def load_slip(path, date_str):
    if not os.path.exists(path):
        return None
    try:
        slip = json.load(open(path))
    except Exception:
        return None
    return slip if slip.get('date') == date_str else None


def play_keep_key(p):
    """Same bet even if a later scan moves the line. Posted plays must not be dropped."""
    return (p.get('aname'), p.get('hname'), p.get('market'), p.get('team_name'), p.get('side'))


def merge_plays(kept, incoming):
    """Keep already-posted plays, including their original line and units, then add new ones."""
    seen = {play_keep_key(x) for x in kept}
    return list(kept) + [x for x in incoming if play_keep_key(x) not in seen]


def carry_forward_slip(date_str, slip_nfl, slip_cbb, slip_cfb, killed):
    """A morning rescan or a tomorrow rerun must not erase plays already on the card.

    The early card is what gets bet the night before. When that date becomes today,
    those plays stay even if the new scan would not select them.
    """
    kept_nfl, kept_cbb, kept_cfb, kept_killed = [], [], [], []
    for path in (TODAY_SLIP_JSON, TOMORROW_SLIP_JSON):
        prev = load_slip(path, date_str)
        if not prev:
            continue
        kept_nfl = merge_plays(kept_nfl, prev.get('slip_nfl', []))
        kept_cbb = merge_plays(kept_cbb, prev.get('slip_cbb', []))
        kept_cfb = merge_plays(kept_cfb, prev.get('slip_cfb', []))
        kept_killed = list(dict.fromkeys(kept_killed + prev.get('killed', [])))
    return (
        one_full_game_play(merge_plays(kept_nfl, slip_nfl)),
        one_full_game_play(merge_plays(kept_cbb, slip_cbb)),
        one_full_game_play(merge_plays(kept_cfb, slip_cfb)),
        list(dict.fromkeys(kept_killed + list(killed))),
    )


def one_full_game_play(plays):
    """Keep the first posted full-game or team-total play in a game. 1Q plays can stay beside it."""
    seen = set()
    out = []
    for p in plays:
        market = str(p.get('market') or '')
        if market.startswith('Q1') or market == 'SPREAD':
            out.append(p)
            continue
        key = p.get('event_id') or p.get('matchup')
        if key in seen:
            continue
        seen.add(key)
        out.append(p)
    return out


def load_props_rows():
    if not os.path.exists(PROPS_LEDGER):
        return []
    with open(PROPS_LEDGER, newline='') as f:
        return list(csv.DictReader(f))


def props_record(rows):
    w = l = p = 0
    pnl = risk = 0.0
    for r in rows:
        res = (r.get('result') or '').strip().upper()
        if res not in ('W', 'L', 'P'):
            continue
        try:
            units = float(r.get('units') or 0)
        except ValueError:
            units = 0.0
        try:
            odds = int(str(r.get('odds') or '-110').strip())
        except ValueError:
            odds = -110
        try:
            pnl += float(r.get('pnl_units') or 0)
        except ValueError:
            pass
        risk += units if odds > 0 else units * abs(odds) / 100.0
        if res == 'W':
            w += 1
        elif res == 'L':
            l += 1
        else:
            p += 1
    return w, l, p, pnl, risk


def build_props_page(updated_str):
    rows = load_props_rows()
    w, l, p, pnl, risk = props_record(rows)
    decided = w + l
    win_pct = (100 * w / decided) if decided else 0.0
    roi = (100 * pnl / risk) if risk else 0.0
    rec = f"{w}-{l}" + (f"-{p}" if p else '')
    pending = [r for r in rows if (r.get('result') or '').strip().upper() not in ('W', 'L', 'P')]
    graded = [r for r in rows if (r.get('result') or '').strip().upper() in ('W', 'L', 'P')]

    def row_html(r):
        res = (r.get('result') or '').strip().upper()
        side = 'UNDER' if r.get('side') == 'U' else 'OVER'
        label = f"{r.get('player')} {side} {r.get('line')} {r.get('market')}"
        meta = f"{r.get('units')}U · {r.get('odds')} · {r.get('aname')} @ {r.get('hname')}"
        if res in ('W', 'L', 'P'):
            stat = r.get('stat') or ''
            note = 'did not play' if res == 'P' and not stat else (f"stat {stat}" if stat else '')
            try:
                pnl_u = float(r.get('pnl_units') or 0)
            except ValueError:
                pnl_u = 0.0
            right = f"<b class='{'pos' if pnl_u >= 0 else 'neg'}'>{pnl_u:+.2f}U</b>"
            badge = f"<span class='res res-{res}'>{res}</span>"
        else:
            note = 'pending'
            right = "<span class='sub'>open</span>"
            badge = "<span class='res res-P'>·</span>"
        return (
            f"<div class='row'>{badge}<div class='rplay'>{html.escape(label)}"
            f"<small>{html.escape(meta)}{' · ' + html.escape(note) if note else ''}</small></div>{right}</div>"
        )

    body = f"""
  {nav('props')}
  <header class="hdr">
    <h1>Player Props</h1>
    <div class="sub">Updated {html.escape(updated_str)} · Tracked separately from the main card record</div>
  </header>
  <div class="kpis">
    <div class='kpi'><div class='l'>Props record</div><div class='v'>{rec}</div><div class='m'>{win_pct:.0f}% · graded only</div></div>
    <div class='kpi'><div class='l'>Props units</div><div class='v {'pos' if pnl >= 0 else 'neg'}'>{pnl:+.2f}U</div><div class='m'>not in the main record</div></div>
    <div class='kpi'><div class='l'>Props ROI</div><div class='v {'pos' if roi >= 0 else 'neg'}'>{roi:+.1f}%</div><div class='m'>{len(pending)} still open</div></div>
  </div>
  <div class='sec'><span>Open props</span><span>{len(pending)}</span></div>
  <div class='panel'>{''.join(row_html(r) for r in pending) or "<div class='empty'>No open props.</div>"}</div>
"""
    by_date = {}
    for r in graded:
        by_date.setdefault(r.get('date') or '', []).append(r)
    for date in sorted(by_date, reverse=True):
        day = by_date[date]
        day_pnl = sum(float(r.get('pnl_units') or 0) for r in day)
        body += (
            f"<div class='sec'><span>{html.escape(date)}</span>"
            f"<span class='{'pos' if day_pnl >= 0 else 'neg'}'>{day_pnl:+.2f}U</span></div>"
            f"<div class='panel'>{''.join(row_html(r) for r in day)}</div>"
        )
    if not graded:
        body += "<div class='panel'><div class='empty'>No graded props yet.</div></div>"
    body += "<p class='sub' style='margin-top:12px'>Each prop is kept at the line posted for that day. A later scan does not rewrite it. This record starts Dec 24, when prop scanning began, and it is not included in the main card record.</p>"
    return page('Form Allow Picks · Props', INDEX_CSS, body)


def record_current_props():
    for path in (TODAY_PROPS_JSON, TOMORROW_PROPS_JSON):
        data = None
        if os.path.exists(path):
            try:
                data = json.load(open(path))
            except Exception:
                data = None
        if data:
            grade_props.record_posted_props(data)


def main():
    now = et_now()
    args = [a for a in sys.argv[1:] if not a.startswith('--')]
    use_cache = '--cached' in sys.argv[1:]
    only_tomorrow = '--tomorrow' in sys.argv[1:]
    updated_str = now.astimezone(ZoneInfo('America/Los_Angeles')).strftime('%b %-d, %-I:%M %p %Z')

    if only_tomorrow:
        tmr_date = args[0] if args else (now.date() + datetime.timedelta(days=1)).strftime('%Y%m%d')
        t_nfl, t_cbb, t_cfb, t_killed, _passed = scan.run_scan(tmr_date)
        t_nfl, t_cbb, t_cfb, t_killed = carry_forward_slip(tmr_date, t_nfl, t_cbb, t_cfb, t_killed)
        os.makedirs(os.path.dirname(TOMORROW_SLIP_JSON), exist_ok=True)
        with open(TOMORROW_SLIP_JSON, 'w') as f:
            json.dump({'date': tmr_date, 'slip_nfl': t_nfl, 'slip_cbb': t_cbb, 'slip_cfb': t_cfb, 'killed': t_killed}, f)
        with open(OUT_TOMORROW, 'w') as f:
            f.write(build_tomorrow(tmr_date, updated_str, t_nfl, t_cbb, t_cfb, t_killed, ready=True,
                                   props_data=load_props(TOMORROW_PROPS_JSON, tmr_date)))
        record_current_props()
        with open(OUT_PROPS, 'w') as f:
            f.write(build_props_page(updated_str))
        print(f"wrote tomorrow.html for {tmr_date} ({len(t_nfl)} NFL, {len(t_cbb)} CBB, {len(t_cfb)} CFB)")
        return

    date_str = args[0] if args else now.strftime('%Y%m%d')
    date_iso = f"{date_str[:4]}-{date_str[4:6]}-{date_str[6:]}"

    slip_nfl, slip_cbb, slip_cfb, killed = [], [], [], []
    loaded_cache = False
    if use_cache and os.path.exists(TODAY_SLIP_JSON):
        try:
            with open(TODAY_SLIP_JSON) as f:
                cached = json.load(f)
            if cached.get('date') == date_str:
                slip_nfl = cached.get('slip_nfl', [])
                slip_cbb = cached.get('slip_cbb', [])
                slip_cfb = cached.get('slip_cfb', [])
                killed = cached.get('killed', [])
                loaded_cache = True
                # Cached rebuilds still have to put the posted card on the ledger,
                # or the grade job has nothing to settle while games are finishing.
                append_slip_to_ledger(date_iso, slip_nfl, slip_cbb, slip_cfb)
        except Exception:
            pass

    # Grading jobs run --cached with no date. If the locked card isn't for today yet, never re-scan here:
    # the page shows the "locks at 9 AM" placeholder until the daily job writes today's card.
    pending_today = use_cache and not loaded_cache
    if not loaded_cache and not pending_today:
        slip_nfl, slip_cbb, slip_cfb, killed, _passed = scan.run_scan(date_str)
        # Keep the night-before early card and any plays already posted for today.
        slip_nfl, slip_cbb, slip_cfb, killed = carry_forward_slip(
            date_str, slip_nfl, slip_cbb, slip_cfb, killed)
        os.makedirs(os.path.dirname(TODAY_SLIP_JSON), exist_ok=True)
        with open(TODAY_SLIP_JSON, 'w') as f:
            json.dump({'date': date_str, 'slip_nfl': slip_nfl, 'slip_cbb': slip_cbb, 'slip_cfb': slip_cfb, 'killed': killed}, f)
        append_slip_to_ledger(date_iso, slip_nfl, slip_cbb, slip_cfb)

    live_plays = load_live_plays(date_iso)
    stats = load_ledger_stats()
    today_props = load_props(TODAY_PROPS_JSON, date_str)
    with open(OUT_INDEX, 'w') as f:
        f.write(build_index(date_str, updated_str, slip_nfl, slip_cbb, slip_cfb, killed, stats, live_plays,
                            pending=pending_today, props_data=today_props))
    with open(OUT_HISTORY, 'w') as f:
        f.write(build_history(updated_str, stats, now.date()))

    # Keep tomorrow.html in sync with nav/theme: show cached tomorrow slip if it matches tomorrow, else placeholder
    tmr_date = (datetime.date(int(date_str[:4]), int(date_str[4:6]), int(date_str[6:])) + datetime.timedelta(days=1)).strftime('%Y%m%d')
    tmr_ready, t_nfl, t_cbb, t_cfb, t_killed = False, [], [], [], []
    if os.path.exists(TOMORROW_SLIP_JSON):
        try:
            tc = json.load(open(TOMORROW_SLIP_JSON))
            if tc.get('date') == tmr_date:
                tmr_ready = True
                t_nfl, t_cbb, t_cfb, t_killed = tc.get('slip_nfl', []), tc.get('slip_cbb', []), tc.get('slip_cfb', []), tc.get('killed', [])
        except Exception:
            pass
    with open(OUT_TOMORROW, 'w') as f:
        f.write(build_tomorrow(tmr_date, updated_str, t_nfl, t_cbb, t_cfb, t_killed, ready=tmr_ready,
                               props_data=load_props(TOMORROW_PROPS_JSON, tmr_date)))
    record_current_props()
    with open(OUT_PROPS, 'w') as f:
        f.write(build_props_page(updated_str))

    n_props = len((today_props or {}).get('plays', []))
    print(f"wrote index.html + tomorrow.html + props.html + history.html ({len(live_plays)} live, {len(slip_nfl)} NFL, {len(slip_cbb)} CBB, {len(slip_cfb)} CFB, {n_props} props today, ledger {stats['w']}-{stats['l']} {stats['pnl']:+.2f}U)")


if __name__ == '__main__':
    main()
