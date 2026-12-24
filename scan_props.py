"""NFL Player Props scanner using the Form-Allow L6 dual method.

Sources:
- Prop lines: The Odds API (requires ODDS_API_KEY env var; free tier = 500 req/mo)
- Player Form L6: ESPN athlete gamelog (by stat name, most recent 6 games played)
- Defense Allow: opponent's L6 per-game yards/catches allowed, ranked 1-32 across the NFL
  (1 = stingiest, 32 = most generous). Projection = player L6 avg x (opp allowed / league avg).

Markets:
- player_pass_yds      (min gap 15.0)
- player_rush_yds      (min gap 8.0)
- player_reception_yds (min gap 7.0)
- player_receptions    (min gap 0.8)

Writes data/today-props.json for build_site.py -> props.html.
"""
import datetime
import json
import os
import re
import sys
import urllib.parse
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from zoneinfo import ZoneInfo

HERE = os.path.dirname(os.path.abspath(__file__))
OUT_JSON = os.path.join(HERE, 'data', 'today-props.json')
UA = {'User-Agent': 'Mozilla/5.0'}

# market key: (label, min gap, player gamelog stat name, defense allowed metric)
MARKETS = {
    'player_pass_yds':      ('Pass Yds',   15.0, 'passingYards',   'pass_yds'),
    'player_rush_yds':      ('Rush Yds',    8.0, 'rushingYards',   'rush_yds'),
    'player_reception_yds': ('Rec Yds',     7.0, 'receivingYards', 'pass_yds'),
    'player_receptions':    ('Receptions',  0.8, 'receptions',     'completions'),
}
DEF_LABEL = {'pass_yds': 'pass yds', 'rush_yds': 'rush yds', 'completions': 'catches'}
ALLOW_MIN_RANK_OVER = 17   # overs need a bottom-half defense (rank 17-32)
ALLOW_MAX_RANK_UNDER = 16  # unders need a top-half defense (rank 1-16)


def get_json(url, timeout=20):
    req = urllib.request.Request(url, headers=UA)
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        return json.loads(resp.read())


def norm_name(s):
    return re.sub(r'[^a-z0-9]', '', (s or '').lower())


def fetch_espn_nfl_games(date_str):
    url = f'https://site.api.espn.com/apis/site/v2/sports/football/nfl/scoreboard?dates={date_str}&limit=100'
    try:
        evs = get_json(url).get('events') or []
    except Exception:
        return []
    out = []
    for ev in evs:
        c = (ev.get('competitions') or [{}])[0]
        if (c.get('status') or {}).get('type', {}).get('state') != 'pre':
            continue
        tm = {x['homeAway']: x['team'] for x in c.get('competitors', [])}
        if 'home' in tm and 'away' in tm:
            out.append({'id': ev['id'], 'iso': ev['date'], 'h': tm['home'], 'a': tm['away']})
    return out


def fetch_roster_map(team_id):
    try:
        d = get_json(f'https://site.api.espn.com/apis/site/v2/sports/football/nfl/teams/{team_id}/roster')
    except Exception:
        return {}
    out = {}
    for grp in d.get('athletes') or []:
        for ath in grp.get('items') or []:
            nm = norm_name(ath.get('displayName'))
            pos = ((ath.get('position') or {}).get('abbreviation') or '').upper()
            if nm and ath.get('id'):
                out[nm] = {'id': str(ath['id']), 'name': ath.get('displayName', ''), 'pos': pos, 'team_id': str(team_id)}
    return out


def fetch_player_l6(athlete_id, stat_name):
    url = f'https://site.web.api.espn.com/apis/common/v3/sports/football/nfl/athletes/{athlete_id}/gamelog'
    try:
        d = get_json(url)
    except Exception:
        return []
    names = d.get('names') or []
    if stat_name not in names:
        return []
    idx = names.index(stat_name)
    meta = d.get('events') or {}
    rows = []
    for st in d.get('seasonTypes') or []:
        if 'preseason' in (st.get('displayName') or '').lower():
            continue
        for cat in st.get('categories') or []:
            for ev in cat.get('events') or []:
                stats = ev.get('stats') or []
                if idx < len(stats):
                    try:
                        val = float(str(stats[idx]).replace(',', ''))
                    except ValueError:
                        continue
                    rows.append(((meta.get(ev.get('eventId')) or {}).get('gameDate', ''), val))
    rows.sort(key=lambda r: r[0], reverse=True)
    return [v for _, v in rows[:6]]


def _team_stat(tblk, name):
    for x in tblk.get('statistics') or []:
        if x.get('name') == name:
            dv = str(x.get('displayValue') or '')
            try:
                if name == 'completionAttempts':
                    return float(dv.split('/')[0])
                return float(dv.replace(',', ''))
            except ValueError:
                return None
    return None


def build_defense_table():
    """Per team: L6 avg of opponent pass yds / rush yds / completions allowed, plus 1-32 rank per metric."""
    try:
        d = get_json('https://site.api.espn.com/apis/site/v2/sports/football/nfl/teams')
        teams = [t['team'] for t in d['sports'][0]['leagues'][0]['teams']]
    except Exception:
        return {}
    team_ids = [str(t['id']) for t in teams]

    def sched(tid):
        try:
            evs = get_json(f'https://site.api.espn.com/apis/site/v2/sports/football/nfl/teams/{tid}/schedule').get('events') or []
        except Exception:
            return tid, []
        done = [ev for ev in evs if (ev.get('competitions') or [{}])[0].get('status', {}).get('type', {}).get('completed')]
        done.sort(key=lambda ev: ev.get('date', ''))
        return tid, [ev['id'] for ev in done[-6:]]

    with ThreadPoolExecutor(12) as ex:
        last6 = dict(ex.map(sched, team_ids))

    def box(eid):
        try:
            s = get_json(f'https://site.api.espn.com/apis/site/v2/sports/football/nfl/summary?event={eid}')
        except Exception:
            return eid, {}
        out = {}
        for t in (s.get('boxscore') or {}).get('teams') or []:
            out[str((t.get('team') or {}).get('id'))] = {
                'pass_yds': _team_stat(t, 'netPassingYards'),
                'rush_yds': _team_stat(t, 'rushingYards'),
                'completions': _team_stat(t, 'completionAttempts'),
            }
        return eid, out

    all_eids = sorted({e for v in last6.values() for e in v})
    with ThreadPoolExecutor(12) as ex:
        boxes = dict(ex.map(box, all_eids))

    table = {}
    for tid, eids in last6.items():
        vals = {'pass_yds': [], 'rush_yds': [], 'completions': []}
        for eid in eids:
            bx = boxes.get(eid) or {}
            opp = next((v for k, v in bx.items() if k != tid), None)
            if not opp:
                continue
            for m in vals:
                if opp.get(m) is not None:
                    vals[m].append(opp[m])
        if all(len(v) >= 4 for v in vals.values()):
            table[tid] = {m: sum(v) / len(v) for m, v in vals.items()}

    for m in ('pass_yds', 'rush_yds', 'completions'):
        order = sorted(table, key=lambda t: table[t][m])
        lg = sum(table[t][m] for t in table) / len(table) if table else 0
        for i, t in enumerate(order, 1):
            table[t][f'{m}_rank'] = i
            table[t][f'{m}_lg'] = lg
    return table


DIAG = {}


def et_date_of(iso):
    # Odds API commence_time is UTC; game-day matching uses the Eastern date (late-night ET games are next day UTC)
    try:
        dt = datetime.datetime.fromisoformat((iso or '').replace('Z', '+00:00'))
        return dt.astimezone(ZoneInfo('America/New_York')).strftime('%Y-%m-%d')
    except Exception:
        return ''


def fetch_odds_api_props(api_key, date_iso):
    base = 'https://api.the-odds-api.com/v4/sports/americanfootball_nfl'
    try:
        events = get_json(f'{base}/events?apiKey={urllib.parse.quote(api_key)}')
    except Exception as e:
        DIAG['error'] = f'events request failed: {type(e).__name__} {e}'[:300]
        return []
    DIAG['events_total'] = len(events)
    DIAG['events_on_date'] = [f"{ev.get('away_team')} @ {ev.get('home_team')} {ev.get('commence_time')}" for ev in events if et_date_of(ev.get('commence_time')) == date_iso]
    DIAG['first_events'] = [f"{ev.get('away_team')} @ {ev.get('home_team')} {ev.get('commence_time')}" for ev in events[:5]]
    mkts = ','.join(MARKETS.keys())
    props = []
    for ev in events:
        if et_date_of(ev.get('commence_time')) != date_iso:
            continue
        url = f"{base}/events/{ev['id']}/odds?apiKey={urllib.parse.quote(api_key)}&regions=us&markets={mkts}&oddsFormat=american"
        try:
            od = get_json(url)
        except Exception as e:
            DIAG['error'] = f'odds request failed: {type(e).__name__} {e}'[:300]
            continue
        DIAG.setdefault('bookmakers', 0)
        DIAG['bookmakers'] += len(od.get('bookmakers') or [])
        # Take first bookmaker with lines for each (player, market)
        seen = {}
        for bm in od.get('bookmakers') or []:
            for m in bm.get('markets') or []:
                mkey = m.get('key')
                if mkey not in MARKETS:
                    continue
                for oc in m.get('outcomes') or []:
                    pname = oc.get('description') or ''
                    side = (oc.get('name') or '').upper()
                    pt = oc.get('point')
                    if not pname or pt is None or side not in ('OVER', 'UNDER'):
                        continue
                    k = (norm_name(pname), mkey)
                    if k not in seen:
                        seen[k] = {
                            'player': pname,
                            'market_key': mkey,
                            'line': float(pt),
                            'away': ev.get('away_team', ''),
                            'home': ev.get('home_team', ''),
                            'iso': ev.get('commence_time', ''),
                            'book': bm.get('title', ''),
                        }
        props.extend(seen.values())
    return props


def run_prop_scan(date_str):
    date_iso = f"{date_str[:4]}-{date_str[4:6]}-{date_str[6:]}"
    api_key = (os.environ.get('ODDS_API_KEY') or '').strip()
    if not api_key:
        return {'date': date_str, 'status': 'missing_key', 'plays': []}

    espn_games = fetch_espn_nfl_games(date_str)
    if not espn_games:
        return {'date': date_str, 'status': 'no_games', 'plays': []}

    raw_props = fetch_odds_api_props(api_key, date_iso)
    if not raw_props:
        return {'date': date_str, 'status': 'no_lines', 'plays': [], 'diag': dict(DIAG)}

    # Build roster lookup for teams playing today
    team_ids = {g['h']['id'] for g in espn_games} | {g['a']['id'] for g in espn_games}
    roster = {}
    with ThreadPoolExecutor(8) as ex:
        for rm in ex.map(fetch_roster_map, team_ids):
            roster.update(rm)

    game_by_team = {}
    for g in espn_games:
        game_by_team[str(g['h']['id'])] = (g, str(g['a']['id']), g['h']['displayName'], g['a']['displayName'])
        game_by_team[str(g['a']['id'])] = (g, str(g['h']['id']), g['a']['displayName'], g['h']['displayName'])

    defense = build_defense_table()
    if not defense:
        return {'date': date_str, 'status': 'no_lines', 'plays': [], 'diag': {'error': 'defense table unavailable'}}
    n_teams = len(defense)

    cands = []
    for rp in raw_props:
        ath = roster.get(norm_name(rp['player']))
        if not ath or ath['team_id'] not in game_by_team:
            continue
        g, opp_id, team_name, opp_name = game_by_team[ath['team_id']]
        label, min_gap, stat_name, def_metric = MARKETS[rp['market_key']]
        own = fetch_player_l6(ath['id'], stat_name)
        if len(own) < 4:
            continue
        dd = defense.get(opp_id)
        if not dd:
            continue
        rank = dd[f'{def_metric}_rank']
        allowed = dd[def_metric]
        lg = dd[f'{def_metric}_lg'] or 1.0
        factor = max(0.75, min(1.25, allowed / lg))
        avg_own = sum(own) / len(own)
        proj = avg_own * factor
        line = rp['line']
        need_o = 4 if len(own) >= 6 else 3

        for side in ('O', 'U'):
            oh = sum(1 for v in own if (v > line if side == 'O' else v < line))
            allow_ok = rank >= ALLOW_MIN_RANK_OVER if side == 'O' else rank <= ALLOW_MAX_RANK_UNDER
            # Rank strength on a 0-1 scale toward the bet side (1 = most favorable defense)
            strength = (rank - 1) / (n_teams - 1) if side == 'O' else (n_teams - rank) / (n_teams - 1)
            gap = (proj - line) if side == 'O' else (line - proj)
            if oh >= need_o and allow_ok and gap >= min_gap:
                cands.append({
                    'player': ath['name'],
                    'pos': ath['pos'],
                    'team_name': team_name,
                    'opp_name': opp_name,
                    'aname': g['a']['displayName'],
                    'hname': g['h']['displayName'],
                    'iso': g['iso'],
                    'market': label,
                    'side': side,
                    'line': line,
                    'oh': oh, 'no': len(own),
                    'avg': round(avg_own, 1),
                    'def_rank': rank, 'def_n': n_teams,
                    'def_allowed': round(allowed, 1),
                    'def_label': DEF_LABEL[def_metric],
                    'strength': round(strength, 2),
                    'proj': round(proj, 1),
                    'gap': round(gap, 1),
                    'norm_gap': gap / min_gap,
                    'book': rp['book'],
                })

    cands.sort(key=lambda x: -x['norm_gap'])
    used_players = set()
    plays = []
    for p in cands:
        if p['player'] in used_players:
            continue
        used_players.add(p['player'])
        oh, st, ng = p['oh'], p['strength'], p['norm_gap']
        # strength >= 0.8 ~ bottom/top 6-7 defense; >= 0.65 ~ bottom/top 11
        if oh == 6 and st >= 0.8 and ng >= 2.0:
            u = 2.0
        elif oh >= 5 and st >= 0.65 and ng >= 1.5:
            u = 1.5
        elif oh >= 5 or (st >= 0.65 and ng >= 1.5):
            u = 1.0
        else:
            u = 0.5
        p['units'] = u
        plays.append(p)
        if len(plays) >= 6:
            break

    plays.sort(key=lambda x: (-x['units'], -x['norm_gap']))
    return {'date': date_str, 'status': 'ok', 'plays': plays}


def main():
    now = datetime.datetime.now(ZoneInfo('America/New_York'))
    date_str = sys.argv[1] if len(sys.argv) > 1 else now.strftime('%Y%m%d')
    res = run_prop_scan(date_str)
    os.makedirs(os.path.dirname(OUT_JSON), exist_ok=True)
    with open(OUT_JSON, 'w') as f:
        json.dump(res, f, indent=2)
    print(f"scan_props: {date_str} status={res['status']} plays={len(res['plays'])}")
    if DIAG:
        print(f"diag: {json.dumps(DIAG)}")


if __name__ == '__main__':
    main()
