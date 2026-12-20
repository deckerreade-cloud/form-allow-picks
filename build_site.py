"""Build the shareable Form Allow Picks webpage (index.html).

Combines:
1. Today's automated Preferred Slip (NFL + CBB via scan_venue_blend.py)
2. Overall Record & Running Tally (from brand/grade-ledger.csv)
3. Sport breakdown + Recent Graded Plays log

Run daily by GitHub Actions (or locally) to update GitHub Pages.
"""
import csv
import datetime
import html
import os
import sys
from zoneinfo import ZoneInfo

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)

import scan_venue_blend as scan  # noqa: E402

OUT_HTML = os.path.join(HERE, 'index.html')
LEDGER_CSV = os.path.join(HERE, 'brand', 'grade-ledger.csv')


def et_now():
    return datetime.datetime.now(ZoneInfo('America/New_York'))


def load_ledger_stats():
    if not os.path.exists(LEDGER_CSV):
        return {'w': 0, 'l': 0, 'p': 0, 'pnl': 0.0, 'risk': 0.0, 'by_sport': {}, 'recent': []}
    w = l = pu = 0
    pnl = risk = 0.0
    by_sport = {}
    graded = []
    with open(LEDGER_CSV, newline='') as f:
        for r in csv.DictReader(f):
            res = (r.get('result') or '').strip().upper()
            if res not in ('W', 'L', 'P'):
                continue
            sp = (r.get('sport') or 'OTHER').strip()
            try:
                u = float(r.get('units') or 1.0)
            except ValueError:
                u = 1.0
            try:
                p_u = float(r.get('pnl_units')) if r.get('pnl_units') else (u * 100 / 110 if res == 'W' else (-u if res == 'L' else 0.0))
            except ValueError:
                p_u = u * 100 / 110 if res == 'W' else (-u if res == 'L' else 0.0)

            s = by_sport.setdefault(sp, {'w': 0, 'l': 0, 'p': 0, 'pnl': 0.0, 'risk': 0.0})
            if res == 'W':
                w += 1; s['w'] += 1
            elif res == 'L':
                l += 1; s['l'] += 1
            else:
                pu += 1; s['p'] += 1
            pnl += p_u; s['pnl'] += p_u
            if res != 'P':
                risk += u; s['risk'] += u
            graded.append({
                'date': r.get('date', ''),
                'sport': sp,
                'matchup': r.get('matchup', ''),
                'play': r.get('play', ''),
                'units': u,
                'res': res,
                'pnl': p_u,
            })
    graded.sort(key=lambda x: x['date'], reverse=True)
    return {'w': w, 'l': l, 'p': pu, 'pnl': pnl, 'risk': risk, 'by_sport': by_sport, 'recent': graded[:25]}


def kickoff_et(iso):
    try:
        dt = datetime.datetime.fromisoformat(iso.replace('Z', '+00:00'))
        return dt.astimezone(ZoneInfo('America/New_York')).strftime('%a %-I:%M %p ET')
    except Exception:
        return ''


def describe_play(p):
    side = 'OVER' if p['side'] == 'O' else 'UNDER'
    if p['market'] == 'GAME':
        return f"Game total {side} {p['line']:.1f}"
    return f"{p['team_name']} team total {side} {p['line']:.1f}"


def line_info(p):
    hs = p['hs']
    if hs < 0:
        fav, spread = p['hname'], abs(hs)
    elif hs > 0:
        fav, spread = p['aname'], hs
    else:
        return f"Pick'em · Total {p['tot']:.1f}"
    return f"{fav} −{spread:g} · Total {p['tot']:.1f}"


def unit_tier(u):
    if u >= 2:
        return 't2'
    if u >= 1.5:
        return 't15'
    if u >= 1:
        return 't1'
    return 't05'


def render_play(p):
    tier = unit_tier(p['units'])
    side_word = 'OVER' if p['side'] == 'O' else 'UNDER'
    subject = 'Game total' if p['market'] == 'GAME' else f"{p['team_name']} team total"
    chips = [
        ('Form', f"{p['oh']}/{p['no']}"),
        ('Allow', f"{p['ah']}/{p['na']}"),
        ('Blend', f"{p['blend']:.1f}"),
        ('Gap', f"{p['gap']:+.1f}"),
    ]
    chip_html = ''.join(f"<span class='chip'><b>{k}</b>{html.escape(v)}</span>" for k, v in chips)
    notes = [f"<div class='note-row'><span class='tag'>H2H</span>{html.escape(p['h2h_note'])}</div>"]
    if p['wx']:
        notes.append(f"<div class='note-row'><span class='tag'>Weather</span>{html.escape(p['wx'])}</div>")
    if p['inj']:
        notes.append(f"<div class='note-row'><span class='tag'>Injuries</span>{html.escape('; '.join(p['inj']))}</div>")
    return f"""
    <article class="play {tier}">
      <div class="units"><span class="num">{p['units']:g}</span><span class="u">UNITS</span></div>
      <div class="body">
        <div class="kicker">{html.escape(kickoff_et(p['iso']))}</div>
        <h3>{html.escape(subject)} <span class="side side-{p['side']}">{side_word} {p['line']:.1f}</span></h3>
        <div class="teams">{html.escape(p['aname'])} <span class="at">@</span> {html.escape(p['hname'])}</div>
        <div class="line">{html.escape(line_info(p))}</div>
        <div class="chips">{chip_html}</div>
        {''.join(notes)}
      </div>
    </article>"""


def build_html(date_str, updated_str, slip_nfl, slip_cbb, killed, passed_notes, stats):
    d = datetime.date(int(date_str[:4]), int(date_str[4:6]), int(date_str[6:]))
    pretty_date = d.strftime('%A, %B %-d')
    total_u = sum(p['units'] for p in slip_nfl + slip_cbb)
    n_plays = len(slip_nfl) + len(slip_cbb)

    w, l, pu = stats['w'], stats['l'], stats['p']
    win_pct = (100 * w / (w + l)) if (w + l) else 0.0
    roi = (100 * stats['pnl'] / stats['risk']) if stats['risk'] else 0.0
    pnl_cls = 'pos' if stats['pnl'] >= 0 else 'neg'
    record = f"{w}-{l}" + (f"-{pu}" if pu else '')

    by_units = lambda x: (-x['units'], -x['gap'])

    def section(title, plays, empty):
        body = ''.join(render_play(p) for p in sorted(plays, key=by_units)) or f"<div class='empty'>{empty}</div>"
        units = sum(p['units'] for p in plays)
        return f"""
  <section class="sport">
    <div class="sport-head"><h2>{title}</h2><span class="count">{len(plays)} plays · {units:g}U</span></div>
    {body}
  </section>"""

    sport_rows = ''.join(
        f"<div class='srow'><span class='sname'>{html.escape(sp)}</span><span>{s['w']}-{s['l']}</span>"
        f"<span class='{'pos' if s['pnl'] >= 0 else 'neg'}'>{s['pnl']:+.2f}U</span></div>"
        for sp, s in sorted(stats['by_sport'].items())
    ) or "<div class='empty small'>No graded plays yet — tally started fresh.</div>"

    recent = ''.join(
        f"<div class='rrow'><span class='res res-{g['res']}'>{g['res']}</span>"
        f"<span class='rplay'>{html.escape(g['play'])}<small>{html.escape(g['date'])} · {html.escape(g['sport'])} · {g['units']:g}U</small></span>"
        f"<span class='{'pos' if g['pnl'] >= 0 else 'neg'}'>{g['pnl']:+.2f}U</span></div>"
        for g in stats['recent']
    ) or "<div class='empty small'>Graded plays will show up here.</div>"

    kills = ''.join(f"<li>{html.escape(k)}</li>" for k in killed)
    kill_block = f"<section class='panel kill'><h2>Hard kills</h2><ul>{kills}</ul></section>" if kills else ''

    return f"""<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1,viewport-fit=cover">
<meta name="theme-color" content="#07110d">
<title>Form Allow Picks · {pretty_date}</title>
<link rel="preconnect" href="https://fonts.googleapis.com">
<link href="https://fonts.googleapis.com/css2?family=Inter:wght@400;500;600;700;800&family=Oswald:wght@600;700&display=swap" rel="stylesheet">
<style>
  :root {{
    --bg:#07110d; --bg2:#0c1a14; --card:#10211a; --line:#1f3a2e;
    --tx:#eef6f1; --mut:#8fa99b; --acc:#2ee59d; --gold:#f5c451; --blue:#5cc8ff; --red:#ff6b6b;
  }}
  * {{ box-sizing:border-box; }}
  body {{ margin:0; background:radial-gradient(1200px 600px at 50% -200px,#123a2a 0%,var(--bg) 60%); color:var(--tx);
         font-family:Inter,-apple-system,BlinkMacSystemFont,"Segoe UI",sans-serif; -webkit-font-smoothing:antialiased; }}
  .wrap {{ max-width:760px; margin:0 auto; padding:20px 16px 56px; }}
  .hero {{ padding:22px 20px; border-radius:20px; border:1px solid var(--line);
          background:linear-gradient(135deg,#0f2b20 0%,#0a1712 55%,#132a3a 100%); position:relative; overflow:hidden; }}
  .hero:after {{ content:""; position:absolute; right:-60px; top:-60px; width:220px; height:220px; border-radius:50%;
                background:radial-gradient(circle,rgba(46,229,157,.25),transparent 70%); }}
  .logo {{ font-family:Oswald,Inter,sans-serif; letter-spacing:.14em; font-size:13px; color:var(--acc); text-transform:uppercase; }}
  .hero h1 {{ font-family:Oswald,Inter,sans-serif; font-size:34px; line-height:1.05; margin:8px 0 6px; text-transform:uppercase; }}
  .hero .sub {{ color:var(--mut); font-size:13px; }}
  .hero-stats {{ display:flex; gap:8px; flex-wrap:wrap; margin-top:14px; position:relative; z-index:1; }}
  .pill {{ background:rgba(255,255,255,.06); border:1px solid var(--line); padding:6px 12px; border-radius:999px; font-size:12px; font-weight:600; }}
  .pill b {{ color:var(--acc); }}
  .kpis {{ display:grid; grid-template-columns:repeat(4,1fr); gap:8px; margin:14px 0 6px; }}
  .kpi {{ background:var(--card); border:1px solid var(--line); border-radius:14px; padding:12px 8px; text-align:center; }}
  .kpi .l {{ font-size:10px; letter-spacing:.08em; text-transform:uppercase; color:var(--mut); }}
  .kpi .v {{ font-family:Oswald,Inter,sans-serif; font-size:22px; margin-top:4px; }}
  .pos {{ color:var(--acc); }} .neg {{ color:var(--red); }}
  .sport {{ margin-top:26px; }}
  .sport-head {{ display:flex; align-items:baseline; justify-content:space-between; border-bottom:1px solid var(--line); padding-bottom:8px; margin-bottom:12px; }}
  .sport-head h2 {{ font-family:Oswald,Inter,sans-serif; font-size:22px; text-transform:uppercase; letter-spacing:.04em; margin:0; }}
  .count {{ color:var(--mut); font-size:12px; font-weight:600; }}
  .play {{ display:flex; gap:14px; background:var(--card); border:1px solid var(--line); border-radius:16px; padding:14px; margin-bottom:12px; position:relative; }}
  .play:before {{ content:""; position:absolute; left:0; top:14px; bottom:14px; width:4px; border-radius:0 4px 4px 0; background:var(--tier); }}
  .t2 {{ --tier:var(--acc); }} .t15 {{ --tier:var(--blue); }} .t1 {{ --tier:var(--gold); }} .t05 {{ --tier:#7d8f86; }}
  .units {{ flex:0 0 64px; height:64px; border-radius:14px; display:flex; flex-direction:column; align-items:center; justify-content:center;
           background:color-mix(in srgb,var(--tier) 16%,transparent); border:1px solid color-mix(in srgb,var(--tier) 45%,transparent); }}
  .units .num {{ font-family:Oswald,Inter,sans-serif; font-size:26px; color:var(--tier); line-height:1; }}
  .units .u {{ font-size:9px; letter-spacing:.12em; color:var(--mut); margin-top:3px; }}
  .body {{ flex:1; min-width:0; }}
  .kicker {{ font-size:11px; text-transform:uppercase; letter-spacing:.08em; color:var(--mut); font-weight:600; }}
  .play h3 {{ margin:4px 0 6px; font-size:17px; line-height:1.3; }}
  .side {{ display:inline-block; padding:1px 8px; border-radius:6px; font-size:13px; font-weight:800; margin-left:2px; }}
  .side-O {{ background:rgba(46,229,157,.15); color:var(--acc); }}
  .side-U {{ background:rgba(92,200,255,.15); color:var(--blue); }}
  .teams {{ font-size:14px; font-weight:600; }}
  .at {{ color:var(--mut); font-weight:400; padding:0 2px; }}
  .line {{ font-size:12px; color:var(--mut); margin-top:2px; }}
  .chips {{ display:flex; flex-wrap:wrap; gap:6px; margin-top:10px; }}
  .chip {{ font-size:12px; background:var(--bg2); border:1px solid var(--line); border-radius:8px; padding:4px 8px; }}
  .chip b {{ color:var(--mut); font-weight:600; margin-right:5px; }}
  .note-row {{ font-size:12px; color:#c3d6cb; margin-top:8px; display:flex; gap:8px; align-items:flex-start; }}
  .tag {{ flex:0 0 auto; font-size:10px; text-transform:uppercase; letter-spacing:.06em; color:var(--mut); border:1px solid var(--line); border-radius:6px; padding:1px 6px; }}
  .panel {{ background:var(--card); border:1px solid var(--line); border-radius:16px; padding:14px 16px; margin-top:16px; }}
  .panel h2 {{ font-family:Oswald,Inter,sans-serif; font-size:16px; text-transform:uppercase; letter-spacing:.06em; margin:0 0 10px; }}
  .kill {{ border-color:rgba(255,107,107,.4); }}
  .kill ul {{ margin:0; padding-left:18px; color:var(--red); font-size:13px; }}
  .grid2 {{ display:grid; grid-template-columns:1fr 1.4fr; gap:12px; }}
  .srow, .rrow {{ display:flex; align-items:center; justify-content:space-between; gap:10px; padding:8px 0; border-bottom:1px solid var(--line); font-size:13px; }}
  .srow:last-child, .rrow:last-child {{ border-bottom:none; }}
  .sname {{ font-weight:700; }}
  .res {{ flex:0 0 26px; height:26px; border-radius:8px; display:flex; align-items:center; justify-content:center; font-weight:800; font-size:12px; }}
  .res-W {{ background:rgba(46,229,157,.18); color:var(--acc); }} .res-L {{ background:rgba(255,107,107,.18); color:var(--red); }} .res-P {{ background:#1d2a24; color:var(--mut); }}
  .rplay {{ flex:1; min-width:0; }} .rplay small {{ display:block; color:var(--mut); font-size:11px; margin-top:2px; }}
  .empty {{ color:var(--mut); font-size:14px; padding:10px 2px; }} .empty.small {{ font-size:12px; }}
  .disclaimer {{ margin-top:22px; font-size:11px; color:var(--mut); text-align:center; line-height:1.6; }}
  @media (max-width:560px) {{
    .kpis {{ grid-template-columns:repeat(2,1fr); }}
    .grid2 {{ grid-template-columns:1fr; }}
    .hero h1 {{ font-size:28px; }}
  }}
</style>
</head>
<body>
<div class="wrap">
  <header class="hero">
    <div class="logo">@FormAllowPicks</div>
    <h1>{pretty_date}</h1>
    <div class="sub">Updated {html.escape(updated_str)} · Form + allow duals, sized by H2H</div>
    <div class="hero-stats">
      <span class="pill"><b>{n_plays}</b> plays</span>
      <span class="pill"><b>{total_u:g}U</b> total exposure</span>
    </div>
  </header>

  <div class="kpis">
    <div class="kpi"><div class="l">Record</div><div class="v">{record}</div></div>
    <div class="kpi"><div class="l">Units</div><div class="v {pnl_cls}">{stats['pnl']:+.2f}</div></div>
    <div class="kpi"><div class="l">Win %</div><div class="v">{win_pct:.1f}%</div></div>
    <div class="kpi"><div class="l">ROI</div><div class="v {pnl_cls}">{roi:+.1f}%</div></div>
  </div>
{section('NFL', slip_nfl, 'No qualifying NFL plays today.')}
{section('College Basketball', slip_cbb, 'No qualifying college basketball plays today.')}
  {kill_block}

  <div class="grid2">
    <section class="panel"><h2>By sport</h2>{sport_rows}</section>
    <section class="panel"><h2>Recent results</h2>{recent}</section>
  </div>

  <p class="disclaimer">Shop real lines before kickoff — skip a play if the number moves past the card.<br>18+ · For entertainment only · Not financial advice</p>
</div>
</body>
</html>
"""


def main():
    now = et_now()
    date_str = sys.argv[1] if len(sys.argv) > 1 else now.strftime('%Y%m%d')
    slip_nfl, slip_cbb, killed, passed_notes = scan.run_scan(date_str)
    stats = load_ledger_stats()
    updated_str = now.strftime('%b %d, %I:%M %p ET')
    page = build_html(date_str, updated_str, slip_nfl, slip_cbb, killed, passed_notes, stats)
    with open(OUT_HTML, 'w') as f:
        f.write(page)
    print(f"wrote {OUT_HTML} ({len(slip_nfl)} NFL, {len(slip_cbb)} CBB, ledger {stats['w']}-{stats['l']})")


if __name__ == '__main__':
    main()
