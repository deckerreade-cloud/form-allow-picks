"""Grade posted player props into brand/props-ledger.csv, separate from the main card record.

A prop is logged the first time it is posted for a date. A later scan does not
change that line, price, or unit size.

Usage:
    python3 grade_props.py            # grade finished props in place
    python3 grade_props.py --dry-run  # preview without writing
"""
import csv
import json
import os
import re
import sys
import urllib.request

HERE = os.path.dirname(os.path.abspath(__file__))
LEDGER_CSV = os.path.join(HERE, 'brand', 'props-ledger.csv')
FIELDS = [
    'date', 'sport', 'player', 'team', 'opp', 'aname', 'hname', 'market', 'side',
    'line', 'units', 'odds', 'book', 'result', 'stat', 'pnl_units', 'notes',
]
SPORT_PATH = {
    'NFL': ('football/nfl', '&limit=100'),
    'CFB': ('football/college-football', '&groups=80&limit=300'),
}
STAT_FOR_MARKET = {
    'Rec Yds': ('receiving', 'YDS'),
    'Receptions': ('receiving', 'REC'),
    'Rush Yds': ('rushing', 'YDS'),
    'Pass Yds': ('passing', 'YDS'),
}


def norm_name(s):
    return re.sub(r'[^a-z0-9]', '', (s or '').lower().replace('jr', '').replace('sr', ''))


def get_json(url):
    req = urllib.request.Request(url, headers={'User-Agent': 'Mozilla/5.0'})
    with urllib.request.urlopen(req, timeout=25) as resp:
        return json.loads(resp.read())


def calc_pnl(res, units, odds_str):
    """Same unit convention as the main card: minus odds are to-win, plus odds are risk."""
    if res == 'P':
        return 0.0
    try:
        odds = int(str(odds_str or '-110').strip())
    except ValueError:
        odds = -110
    if res == 'W':
        return round(units * odds / 100.0, 4) if odds > 0 else round(units, 4)
    return round(-units, 4) if odds > 0 else round(-units * abs(odds) / 100.0, 4)


def load_rows():
    if not os.path.exists(LEDGER_CSV):
        return []
    with open(LEDGER_CSV, newline='') as f:
        return list(csv.DictReader(f))


def save_rows(rows):
    os.makedirs(os.path.dirname(LEDGER_CSV), exist_ok=True)
    with open(LEDGER_CSV, 'w', newline='') as f:
        w = csv.DictWriter(f, fieldnames=FIELDS)
        w.writeheader()
        for r in rows:
            w.writerow({k: r.get(k, '') for k in FIELDS})


def prop_key(date_iso, player, market, side):
    return (date_iso, norm_name(player), market, side)


def record_posted_props(props_data):
    """Append props the first time they are posted. Keep the original line if a later scan moves it."""
    if not props_data or not props_data.get('date'):
        return 0
    date_raw = str(props_data['date'])
    if len(date_raw) != 8:
        return 0
    date_iso = f"{date_raw[:4]}-{date_raw[4:6]}-{date_raw[6:]}"
    rows = load_rows()
    seen = {prop_key(r.get('date'), r.get('player'), r.get('market'), r.get('side')) for r in rows}
    added = 0
    for p in props_data.get('plays') or []:
        key = prop_key(date_iso, p.get('player'), p.get('market'), p.get('side'))
        if key in seen:
            continue
        seen.add(key)
        odds = p.get('odds')
        rows.append({
            'date': date_iso,
            'sport': p.get('sport') or 'NFL',
            'player': p.get('player') or '',
            'team': p.get('team_name') or '',
            'opp': p.get('opp_name') or '',
            'aname': p.get('aname') or '',
            'hname': p.get('hname') or '',
            'market': p.get('market') or '',
            'side': p.get('side') or '',
            'line': f"{float(p['line']):g}" if p.get('line') is not None else '',
            'units': f"{float(p.get('units') or 0):g}",
            'odds': f"{int(odds):+d}" if odds is not None else '-110',
            'book': p.get('book') or '',
            'result': '',
            'stat': '',
            'pnl_units': '',
            'notes': 'first posted line',
        })
        added += 1
    if added:
        save_rows(rows)
    return added


def fetch_events(sport, date_str):
    cfg = SPORT_PATH.get(sport)
    if not cfg:
        return []
    path, extra = cfg
    try:
        return get_json(f"https://site.api.espn.com/apis/site/v2/sports/{path}/scoreboard?dates={date_str}{extra}").get('events') or []
    except Exception:
        return []


def match_event(events, aname, hname):
    want_a, want_h = norm_name(aname), norm_name(hname)
    for ev in events:
        comp = (ev.get('competitions') or [{}])[0]
        names = {}
        for c in comp.get('competitors') or []:
            names[c.get('homeAway')] = norm_name((c.get('team') or {}).get('displayName'))
        if names.get('away') == want_a and names.get('home') == want_h:
            return ev, comp
    return None, None


def player_stat(summary, player, market):
    spec = STAT_FOR_MARKET.get(market)
    if not spec:
        return None, 'unknown market'
    group, label = spec
    target = norm_name(player)
    found_player = False
    for blk in (summary.get('boxscore') or {}).get('players') or []:
        for st in blk.get('statistics') or []:
            if (st.get('name') or '').lower() != group:
                continue
            labels = [k.upper() for k in (st.get('labels') or [])]
            if label not in labels:
                continue
            idx = labels.index(label)
            for ath in st.get('athletes') or []:
                nm = norm_name((ath.get('athlete') or {}).get('displayName'))
                if nm != target and target not in nm and nm not in target:
                    continue
                found_player = True
                arr = ath.get('stats') or []
                if idx >= len(arr):
                    return None, 'stat missing'
                try:
                    return float(str(arr[idx]).replace(',', '')), ''
                except ValueError:
                    return None, 'stat missing'
    # Injury report: Out and absent from the box means the prop is void.
    for team in summary.get('injuries') or []:
        for inj in team.get('injuries') or []:
            nm = norm_name((inj.get('athlete') or {}).get('displayName'))
            status = (inj.get('status') or '').lower()
            if (nm == target or target in nm or nm in target) and status in ('out', 'injured reserve', 'suspension'):
                return None, 'did not play'
    if found_player:
        return None, 'stat missing'
    # Played but no line in that stat group: books grade that as 0.
    blob = json.dumps(summary)
    if player and player.split()[-1].lower() in blob.lower() and player.split()[0].lower() in blob.lower():
        return 0.0, 'no stat line, graded as 0'
    return None, 'player not found'


def grade_pending(dry_run=False):
    rows = load_rows()
    cache_events = {}
    cache_summary = {}
    graded = 0
    for r in rows:
        if (r.get('result') or '').strip().upper() in ('W', 'L', 'P'):
            continue
        sport = (r.get('sport') or '').strip().upper()
        date_str = (r.get('date') or '').replace('-', '')
        if sport not in SPORT_PATH or len(date_str) != 8:
            continue
        key = (sport, date_str)
        if key not in cache_events:
            cache_events[key] = fetch_events(sport, date_str)
        ev, comp = match_event(cache_events[key], r.get('aname'), r.get('hname'))
        if not ev:
            continue
        status = ((comp.get('status') or {}).get('type') or {})
        if not status.get('completed'):
            continue
        path = SPORT_PATH[sport][0]
        if ev['id'] not in cache_summary:
            try:
                cache_summary[ev['id']] = get_json(
                    f"https://site.api.espn.com/apis/site/v2/sports/{path}/summary?event={ev['id']}")
            except Exception:
                continue
        stat, note = player_stat(cache_summary[ev['id']], r.get('player'), r.get('market'))
        if note == 'did not play':
            res = 'P'
            stat_txt = ''
        elif stat is None:
            continue
        else:
            line = float(r['line'])
            if stat == line:
                res = 'P'
            elif r.get('side') == 'O':
                res = 'W' if stat > line else 'L'
            else:
                res = 'W' if stat < line else 'L'
            stat_txt = f"{stat:g}"
        try:
            units = float(r.get('units') or 0)
        except ValueError:
            units = 0.0
        pnl = calc_pnl(res, units, r.get('odds'))
        r['result'] = res
        r['stat'] = stat_txt
        r['pnl_units'] = f"{pnl:g}"
        if note:
            r['notes'] = ((r.get('notes') or '') + '; ' + note).strip('; ')
        graded += 1
        print(f"{'[DRY] ' if dry_run else ''}Graded {r['date']} {r['player']} {r['side']}{r['line']} {r['market']} -> {res} ({pnl:+.2f}U) stat {stat_txt or note}")
    if not dry_run and graded:
        save_rows(rows)
    print(f"grade_props: {graded} prop(s) graded")
    return graded


def main():
    dry = '--dry-run' in sys.argv[1:]
    # Record whatever is currently posted before grading, so a finished game is not missed.
    for path in (
        os.path.join(HERE, 'data', 'today-props.json'),
        os.path.join(HERE, 'data', 'tomorrow-props.json'),
    ):
        if os.path.exists(path):
            try:
                record_posted_props(json.load(open(path)))
            except Exception as exc:
                print(f"grade_props: could not record {path}: {exc}")
    grade_pending(dry_run=dry)


if __name__ == '__main__':
    main()
