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


def render_play(p):
    u_cls = 'u2' if p['units'] >= 2 else ('u15' if p['units'] >= 1.5 else ('u1' if p['units'] >= 1 else 'u05'))
    meta = f"Form {p['oh']}/{p['no']} · Allow {p['ah']}/{p['na']} · blend {p['blend']:.1f} (gap {p['gap']:+.1f}) · {p['h2h_note']}"
    extras = []
    if p['wx']:
        extras.append(f"<div class='sub'>WX: {html.escape(p['wx'])}</div>")
    if p['inj']:
        extras.append(f"<div class='sub'>INJ: {html.escape('; '.join(p['inj']))}</div>")
    return (
        f"<div class='card'>"
        f"<div class='row'><span class='badge {u_cls}'>{p['units']:.1f}U</span>"
        f"<span class='play'>{html.escape(describe_play(p))}</span></div>"
        f"<div class='match'>{html.escape(p['aname'])} @ {html.escape(p['hname'])}</div>"
        f"<div class='sub'>{html.escape(kickoff_et(p['iso']))} · {html.escape(line_info(p))}</div>"
        f"<div class='meta'>{html.escape(meta)}</div>"
        f"{''.join(extras)}</div>"
    )


def build_html(date_str, updated_str, slip_nfl, slip_cbb, killed, passed_notes, stats):
    iso = f"{date_str[:4]}-{date_str[4:6]}-{date_str[6:]}"
    total_u = sum(p['units'] for p in slip_nfl + slip_cbb)
    cbb_u = sum(p['units'] for p in slip_cbb[:3])

    w, l, pu = stats['w'], stats['l'], stats['p']
    win_pct = (100 * w / (w + l)) if (w + l) else 0.0
    roi = (100 * stats['pnl'] / stats['risk']) if stats['risk'] else 0.0
    pnl_cls = 'pos' if stats['pnl'] >= 0 else 'neg'

    sport_rows = []
    for sp, s in sorted(stats['by_sport'].items()):
        sw, sl = s['w'], s['l']
        spct = (100 * sw / (sw + sl)) if (sw + sl) else 0.0
        sroi = (100 * s['pnl'] / s['risk']) if s['risk'] else 0.0
        sc = 'pos' if s['pnl'] >= 0 else 'neg'
        sport_rows.append(
            f"<tr><td>{html.escape(sp)}</td><td>{sw}-{sl}</td><td>{spct:.1f}%</td>"
            f"<td class='{sc}'>{s['pnl']:+.2f}U</td><td class='{sc}'>{sroi:+.1f}%</td></tr>"
        )
    sport_tbl = ''.join(sport_rows) or "<tr><td colspan='5' class='mut'>No graded plays yet.</td></tr>"

    recent_rows = []
    for g in stats['recent']:
        rc = 'pos' if g['res'] == 'W' else ('neg' if g['res'] == 'L' else 'mut')
        recent_rows.append(
            f"<tr><td>{html.escape(g['date'])}</td><td>{html.escape(g['sport'])}</td>"
            f"<td>{html.escape(g['play'])}</td><td>{g['units']:.1f}U</td>"
            f"<td class='{rc}'>{g['res']} ({g['pnl']:+.2f}U)</td></tr>"
        )
    recent_tbl = ''.join(recent_rows) or "<tr><td colspan='5' class='mut'>No graded plays yet.</td></tr>"

    by_units = lambda x: (-x['units'], -x['gap'])
    nfl_html = ''.join(render_play(p) for p in sorted(slip_nfl, key=by_units)) or "<div class='empty'>No qualifying NFL plays today.</div>"
    cbb_html = ''.join(render_play(p) for p in sorted(slip_cbb, key=by_units)) or "<div class='empty'>No qualifying CBB plays today.</div>"
    kill_html = ''.join(f"<li>{html.escape(k)}</li>" for k in killed) or "<li>None</li>"

    return f"""<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>Form Allow Picks — {iso}</title>
<style>
  :root {{ --bg:#0d1117; --card:#161b22; --bd:#30363d; --tx:#e6edf3; --mut:#8b949e; --g:#3fb950; --y:#d29922; --b:#58a6ff; --r:#f85149; }}
  * {{ box-sizing:border-box; }}
  body {{ margin:0; padding:16px 16px 48px; background:var(--bg); color:var(--tx); font-family:-apple-system,BlinkMacSystemFont,"Segoe UI",Roboto,sans-serif; max-width:740px; margin-inline:auto; }}
  header {{ margin-bottom:16px; border-bottom:1px solid var(--bd); padding-bottom:14px; }}
  .brand {{ font-size:12px; text-transform:uppercase; letter-spacing:.1em; color:var(--b); font-weight:700; }}
  h1 {{ font-size:24px; margin:4px 0 4px; }}
  .subhdr {{ color:var(--mut); font-size:13px; }}
  .kpis {{ display:grid; grid-template-columns:repeat(3,1fr); gap:10px; margin:16px 0; }}
  .kpi {{ background:var(--card); border:1px solid var(--bd); border-radius:12px; padding:12px; text-align:center; }}
  .kpi .lbl {{ font-size:11px; text-transform:uppercase; letter-spacing:.06em; color:var(--mut); }}
  .kpi .val {{ font-size:20px; font-weight:800; margin-top:4px; }}
  .pos {{ color:var(--g); }}
  .neg {{ color:var(--r); }}
  .mut {{ color:var(--mut); }}
  .pills {{ display:flex; gap:8px; flex-wrap:wrap; margin:10px 0; }}
  .pill {{ padding:4px 10px; border-radius:999px; background:#1f2937; color:var(--tx); font-size:12px; font-weight:600; }}
  .note {{ margin:12px 0; padding:10px 12px; border:1px solid var(--bd); border-radius:10px; background:#11161d; color:var(--mut); font-size:12px; }}
  h2 {{ font-size:14px; text-transform:uppercase; letter-spacing:.08em; color:var(--mut); margin:24px 0 10px; }}
  .card {{ background:var(--card); border:1px solid var(--bd); border-radius:12px; padding:12px 14px; margin-bottom:10px; }}
  .row {{ display:flex; align-items:center; gap:8px; flex-wrap:wrap; }}
  .badge {{ padding:2px 8px; border-radius:6px; font-size:12px; font-weight:700; color:#0d1117; }}
  .u2 {{ background:var(--g); }}
  .u15 {{ background:var(--b); }}
  .u1 {{ background:var(--y); }}
  .u05 {{ background:#8b949e; }}
  .play {{ font-size:16px; font-weight:700; }}
  .time {{ margin-left:auto; font-size:12px; color:var(--mut); }}
  .match {{ margin-top:6px; font-size:14px; font-weight:600; color:var(--tx); }}
  .meta {{ margin-top:6px; font-size:13px; color:#c9d1d9; }}
  .sub {{ margin-top:4px; font-size:12px; color:var(--mut); }}
  .empty {{ color:var(--mut); font-size:14px; padding:8px 0; }}
  table {{ width:100%; border-collapse:collapse; background:var(--card); border:1px solid var(--bd); border-radius:12px; overflow:hidden; font-size:13px; }}
  th, td {{ padding:9px 10px; text-align:left; border-bottom:1px solid var(--bd); }}
  th {{ font-size:11px; text-transform:uppercase; letter-spacing:.06em; color:var(--mut); background:#11161d; }}
  tr:last-child td {{ border-bottom:none; }}
  ul {{ margin:6px 0 0; padding-left:18px; color:var(--r); font-size:13px; }}
  footer {{ margin-top:28px; color:var(--mut); font-size:12px; text-align:center; }}
</style>
</head>
<body>
  <header>
    <div class="brand">@FormAllowPicks</div>
    <h1>Daily Card — {iso}</h1>
    <div class="subhdr">Auto-updated {html.escape(updated_str)} · Venue-split L6 duals + blend gap + H2H</div>
    <div class="pills">
      <span class="pill">Today's Exposure: {total_u:.1f}U</span>
      <span class="pill">CBB Tighter (Top 3): {cbb_u:.1f}U</span>
    </div>
  </header>

  <section class="kpis">
    <div class="kpi"><div class="lbl">Ledger Record</div><div class="val">{w}-{l}{f'-{pu}' if pu else ''}</div></div>
    <div class="kpi"><div class="lbl">Running PnL</div><div class="val {pnl_cls}">{stats['pnl']:+.2f}U</div></div>
    <div class="kpi"><div class="lbl">Win % / ROI</div><div class="val {pnl_cls}">{win_pct:.1f}% · {roi:+.1f}%</div></div>
  </section>

  <div class="note">Shop real team totals &amp; game totals before kickoff. 18+ · Entertainment only, not financial advice.</div>

  <h2>NFL — Today's Slip (by unit size)</h2>
  {nfl_html}

  <h2>College Basketball — Today's Slip (by unit size)</h2>
  {cbb_html}

  <h2>Hard Kills</h2>
  <ul>{kill_html}</ul>

  <h2>Record by Sport</h2>
  <table>
    <thead><tr><th>Sport</th><th>Record</th><th>Win %</th><th>PnL</th><th>ROI</th></tr></thead>
    <tbody>{sport_tbl}</tbody>
  </table>

  <h2>Recent Graded Plays</h2>
  <table>
    <thead><tr><th>Date</th><th>Sport</th><th>Play</th><th>Size</th><th>Result</th></tr></thead>
    <tbody>{recent_tbl}</tbody>
  </table>

  <footer>Form Allow Picks · Public Ledger · Auto-published via GitHub Pages</footer>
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
