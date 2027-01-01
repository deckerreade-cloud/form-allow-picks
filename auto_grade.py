"""Automatically grade pending plays in brand/grade-ledger.csv from ESPN final scores.

Run daily before build_site.py in .github/workflows/daily-card.yml.
Usage:
    python3 auto_grade.py            # grade completed pending plays in place
    python3 auto_grade.py --dry-run  # preview without writing
"""
import csv
import datetime
import json
import os
import re
import sys
import urllib.request
from zoneinfo import ZoneInfo

HERE = os.path.dirname(os.path.abspath(__file__))
LEDGER_CSV = os.path.join(HERE, 'brand', 'grade-ledger.csv')
ET = ZoneInfo('America/New_York')

SPORT_API = {
    'NFL': ('football/nfl', '&limit=100'),
    'CBB': ('basketball/mens-college-basketball', '&groups=50&limit=400'),
    'CFB': ('football/college-football', '&groups=80&limit=200'),
}
FIELDS = ['date', 'sport', 'matchup', 'play', 'market', 'units', 'odds', 'result', 'pnl_units', 'h2h_note', 'notes']


def fetch_scoreboard(sport, date_str):
    cfg = SPORT_API.get(sport)
    if not cfg:
        return []
    path, extra = cfg
    url = f"https://site.api.espn.com/apis/site/v2/sports/{path}/scoreboard?dates={date_str}{extra}"
    req = urllib.request.Request(url, headers={'User-Agent': 'Mozilla/5.0'})
    try:
        with urllib.request.urlopen(req, timeout=20) as resp:
            return json.loads(resp.read()).get('events', [])
    except Exception:
        return []


def _period_points(linescores, index):
    if len(linescores) <= index:
        return None
    try:
        return float(linescores[index].get('value'))
    except (TypeError, ValueError, AttributeError):
        return None


def extract_finals(events):
    """Completed games, plus games whose first half is already over.

    A first-half bet can settle at halftime. Full-game bets still wait for the final.
    """
    finals = []
    for ev in events:
        comp = (ev.get('competitions') or [{}])[0]
        status_block = comp.get('status') or {}
        status = status_block.get('type') or {}
        completed = bool(status.get('completed'))
        period = status_block.get('period') or 0
        detail = f"{status.get('detail') or ''} {status.get('name') or ''}".upper()
        half_done = completed or period > 2 or 'HALFTIME' in detail
        if not completed and not half_done:
            continue
        teams = {'final': completed}
        for c in comp.get('competitors', []):
            ha = c.get('homeAway')
            t = c.get('team') or {}
            try:
                sc = float(c.get('score'))
            except (TypeError, ValueError):
                continue
            ls = c.get('linescores') or []
            q1 = _period_points(ls, 0)
            q2 = _period_points(ls, 1)
            h1 = (q1 + q2) if q1 is not None and q2 is not None else None
            teams[ha] = {
                'abbr': (t.get('abbreviation') or '').upper(),
                'name': (t.get('displayName') or '').upper(),
                'short': (t.get('shortDisplayName') or '').upper(),
                'score': sc,
                'q1': q1,
                'h1': h1,
            }
        if 'away' in teams and 'home' in teams:
            finals.append(teams)
    return finals


def match_game(finals, matchup):
    m = re.match(r'\s*([A-Z0-9.\-& ]+?)\s*@\s*([A-Z0-9.\-& ]+)\s*', (matchup or '').upper())
    if not m:
        return None
    away_q, home_q = m.group(1).strip(), m.group(2).strip()
    for g in finals:
        a, h = g['away'], g['home']
        a_hit = away_q in (a['abbr'], a['short'], a['name']) or away_q in a['name']
        h_hit = home_q in (h['abbr'], h['short'], h['name']) or home_q in h['name']
        if a_hit and h_hit:
            return g
    return None


def calc_pnl(res, units, odds_str):
    # Card units are "to win" on favorites (matches the tracker): a 1.5U win at -110 pays +1.5U
    # and a loss costs 1.65U. On plus-money odds the units are the risk.
    if res == 'P':
        return 0.0
    try:
        odds = int(str(odds_str or '-110').strip())
    except ValueError:
        odds = -110
    if res == 'W':
        return round(units * odds / 100.0, 4) if odds > 0 else round(units, 4)
    return round(-units, 4) if odds > 0 else round(-units * abs(odds) / 100.0, 4)


def grade_row(row, game):
    play = (row.get('play') or '').strip()
    market = (row.get('market') or '').strip().upper()
    a, h = game['away'], game['home']
    total_pts = a['score'] + h['score']
    play_u = play.upper()

    # First-half markets settle once the half is over, even if the game is still going.
    if market == 'H1_TT' or '1H' in play_u:
        if a.get('h1') is None or h.get('h1') is None:
            return None
        m_h = re.search(r'\b([A-Z0-9]+)\s+1H\s+TT\s+([OU])\s*(\d+(?:\.\d+)?)', play_u)
        if not m_h:
            return None
        team_abbr, side, line = m_h.group(1), m_h.group(2), float(m_h.group(3))
        if team_abbr == a['abbr'] or team_abbr in a['name']:
            val = a['h1']
        elif team_abbr == h['abbr'] or team_abbr in h['name']:
            val = h['h1']
        else:
            return None
        if val == line:
            return 'P'
        return 'W' if ((side == 'O' and val > line) or (side == 'U' and val < line)) else 'L'

    if not game.get('final', True):
        return None

    # 0. 1st-quarter markets: "LAR 1Q TT U3.5" (Q1_TT), "LAR @ SEA 1Q U7.5" (Q1_GAME)
    if market in ('Q1_TT', 'Q1_GAME'):
        if a.get('q1') is None or h.get('q1') is None:
            return None
        m_q = re.search(r'\b([OU])\s*(\d+(?:\.\d+)?)\s*$', play.upper())
        if not m_q:
            return None
        side, line = m_q.group(1), float(m_q.group(2))
        if market == 'Q1_GAME':
            val = a['q1'] + h['q1']
        else:
            team_abbr = play.upper().split()[0]
            if team_abbr == a['abbr'] or team_abbr in a['name']:
                val = a['q1']
            elif team_abbr == h['abbr'] or team_abbr in h['name']:
                val = h['q1']
            else:
                return None
        if val == line:
            return 'P'
        return 'W' if ((side == 'O' and val > line) or (side == 'U' and val < line)) else 'L'

    # 1. Team total: e.g. "PIT TT O21.0", "GB TT U28.5", "PIT o20.5 -105"
    m_tt = re.search(r'\b([A-Z0-9]+)\s+(?:TT\s+)?([OU])\s*(\d+(?:\.\d+)?)', play.upper())
    if market == 'FG_TT' or (m_tt and 'TT' in play.upper()):
        if not m_tt:
            return None
        team_abbr, side, line = m_tt.group(1), m_tt.group(2), float(m_tt.group(3))
        if team_abbr == a['abbr'] or team_abbr in a['name']:
            val = a['score']
        elif team_abbr == h['abbr'] or team_abbr in h['name']:
            val = h['score']
        else:
            return None
        if val == line:
            return 'P'
        return 'W' if ((side == 'O' and val > line) or (side == 'U' and val < line)) else 'L'

    # 2. Full-game total: e.g. "JAX/HOU O40.5", "Game total U144.5"
    m_gt = re.search(r'\b([OU])\s*(\d+(?:\.\d+)?)', play.upper())
    if market in ('FG_GAME', 'GAME', 'OVER', 'UNDER') and m_gt:
        side, line = m_gt.group(1), float(m_gt.group(2))
        if total_pts == line:
            return 'P'
        return 'W' if ((side == 'O' and total_pts > line) or (side == 'U' and total_pts < line)) else 'L'

    # 3. Spread (e.g. "(Live) PIT +7 -108")
    m_sp = re.search(r'\b([A-Z0-9]+)\s+([+-]\d+(?:\.\d+)?)', play.upper())
    if m_sp and abs(float(m_sp.group(2))) < 60:
        team_abbr, spread = m_sp.group(1), float(m_sp.group(2))
        if team_abbr == a['abbr']:
            margin = a['score'] + spread - h['score']
        elif team_abbr == h['abbr']:
            margin = h['score'] + spread - a['score']
        else:
            return None
        if margin == 0:
            return 'P'
        return 'W' if margin > 0 else 'L'

    return None


def main():
    dry_run = '--dry-run' in sys.argv[1:]
    if not os.path.exists(LEDGER_CSV):
        print('No ledger file found.')
        return

    with open(LEDGER_CSV, newline='') as f:
        rows = list(csv.DictReader(f))

    # Find pending rows for supported sports
    needed = set()
    for r in rows:
        if (r.get('result') or '').strip().upper() in ('W', 'L', 'P'):
            continue
        sp = (r.get('sport') or '').strip().upper()
        dt = (r.get('date') or '').strip().replace('-', '')
        if sp in SPORT_API and len(dt) == 8:
            needed.add((sp, dt))

    cache = {}
    for sp, dt in sorted(needed):
        cache[(sp, dt)] = extract_finals(fetch_scoreboard(sp, dt))

    graded_count = 0
    for r in rows:
        if (r.get('result') or '').strip().upper() in ('W', 'L', 'P'):
            continue
        sp = (r.get('sport') or '').strip().upper()
        dt = (r.get('date') or '').strip().replace('-', '')
        finals = cache.get((sp, dt), [])
        game = match_game(finals, r.get('matchup', ''))
        if not game:
            continue
        res = grade_row(r, game)
        if not res:
            continue
        try:
            u = float(r.get('units') or 1.0)
        except ValueError:
            u = 1.0
        pnl = calc_pnl(res, u, r.get('odds'))
        r['result'] = res
        r['pnl_units'] = f"{pnl:g}"
        a, h = game['away'], game['home']
        market = (r.get('market') or '').strip().upper()
        if (market == 'H1_TT' or '1H' in (r.get('play') or '').upper()) and a.get('h1') is not None and h.get('h1') is not None:
            away_pts, home_pts = a['h1'], h['h1']
            score_note = (
                f"score 1H {a['abbr']} {away_pts:g}, {h['abbr']} {home_pts:g}, "
                f"total {away_pts + home_pts:g}"
            )
        elif market.startswith('Q1') and a.get('q1') is not None and h.get('q1') is not None:
            away_pts, home_pts = a['q1'], h['q1']
            score_note = (
                f"score {a['abbr']} {away_pts:g}, {h['abbr']} {home_pts:g}, "
                f"total {away_pts + home_pts:g}"
            )
        else:
            away_pts, home_pts = a['score'], h['score']
            score_note = (
                f"score {a['abbr']} {away_pts:g}, {h['abbr']} {home_pts:g}, "
                f"total {away_pts + home_pts:g}"
            )
        notes = (r.get('notes') or '').strip()
        if 'score ' not in notes:
            r['notes'] = f"{notes}; {score_note}" if notes else score_note
        graded_count += 1
        print(f"{'[DRY] ' if dry_run else ''}Graded {r['date']} {sp} {r['play']} -> {res} ({pnl:+.2f}U)")

    if not dry_run and graded_count > 0:
        with open(LEDGER_CSV, 'w', newline='') as f:
            w = csv.DictWriter(f, fieldnames=FIELDS)
            w.writeheader()
            for r in rows:
                w.writerow({k: r.get(k, '') for k in FIELDS})
    print(f"auto_grade: {graded_count} play(s) graded")


if __name__ == '__main__':
    main()
