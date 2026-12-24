"""NFL Player Props scanner using the Form-Allow L6 dual method.

Sources:
- Prop lines: The Odds API (requires ODDS_API_KEY env var; free tier = 500 req/mo)
- Player Form L6 & Defense Allow L6: ESPN public API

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

MARKETS = {
    'player_pass_yds':      ('Pass Yds',   15.0, 'passing',   'YDS'),
    'player_rush_yds':      ('Rush Yds',    8.0, 'rushing',   'YDS'),
    'player_reception_yds': ('Rec Yds',     7.0, 'receiving', 'YDS'),
    'player_receptions':    ('Receptions',  0.8, 'receiving', 'REC'),
}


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


def fetch_player_l6(athlete_id, stat_label):
    url = f'https://site.web.api.espn.com/apis/common/v3/sports/football/nfl/athletes/{athlete_id}/gamelog'
    try:
        d = get_json(url)
    except Exception:
        return []
    labels = [x.upper() for x in (d.get('labels') or [])]
    if stat_label not in labels:
        return []
    idx = labels.index(stat_label)
    vals = []
    for st in d.get('seasonTypes') or []:
        for cat in st.get('categories') or []:
            for ev in cat.get('events') or []:
                stats = ev.get('stats') or []
                if idx < len(stats):
                    try:
                        vals.append(float(stats[idx]))
                    except ValueError:
                        pass
    return vals[:6]


def fetch_def_allow_l6(team_id, cat_name, stat_label):
    """Fetch last 6 completed games for team_id and sum opponent stats in cat_name/stat_label."""
    try:
        evs = get_json(f'https://site.api.espn.com/apis/site/v2/sports/football/nfl/teams/{team_id}/schedule').get('events') or []
    except Exception:
        return []
    comp_ids = [ev['id'] for ev in evs if (ev.get('competitions') or [{}])[0].get('status', {}).get('type', {}).get('completed')][-6:]

    def one(eid):
        try:
            s = get_json(f'https://site.api.espn.com/apis/site/v2/sports/football/nfl/summary?event={eid}')
        except Exception:
            return None
        for blk in (s.get('boxscore') or {}).get('players') or []:
            if str((blk.get('team') or {}).get('id')) == str(team_id):
                continue
            for st in blk.get('statistics') or []:
                if (st.get('name') or '').lower() != cat_name:
                    continue
                keys = [k.upper() for k in (st.get('labels') or [])]
                if stat_label not in keys:
                    continue
                idx = keys.index(stat_label)
                # Lead opponent player (max) for rush/rec, total for pass
                nums = []
                for ath in st.get('athletes') or []:
                    arr = ath.get('stats') or []
                    if idx < len(arr):
                        try:
                            nums.append(float(arr[idx]))
                        except ValueError:
                            pass
                if not nums:
                    return 0.0
                return sum(nums) if cat_name == 'passing' else max(nums)
        return None

    with ThreadPoolExecutor(6) as ex:
        res = [v for v in ex.map(one, comp_ids) if v is not None]
    return res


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

    def_cache = {}
    cands = []
    for rp in raw_props:
        ath = roster.get(norm_name(rp['player']))
        if not ath or ath['team_id'] not in game_by_team:
            continue
        g, opp_id, team_name, opp_name = game_by_team[ath['team_id']]
        label, min_gap, cat_name, stat_col = MARKETS[rp['market_key']]
        own = fetch_player_l6(ath['id'], stat_col)
        if len(own) < 4:
            continue
        dk = (opp_id, cat_name, stat_col)
        if dk not in def_cache:
            def_cache[dk] = fetch_def_allow_l6(opp_id, cat_name, stat_col)
        allow = def_cache[dk]
        if len(allow) < 4:
            continue

        avg = lambda v: sum(v) / len(v)
        blend = (avg(own) + avg(allow)) / 2
        line = rp['line']
        need_o = 4 if len(own) >= 6 else 3
        need_a = 4 if len(allow) >= 6 else 3

        for side in ('O', 'U'):
            oh = sum(1 for v in own if (v > line if side == 'O' else v < line))
            ah = sum(1 for v in allow if (v > line if side == 'O' else v < line))
            gap = (blend - line) if side == 'O' else (line - blend)
            if oh >= need_o and ah >= need_a and gap >= min_gap:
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
                    'ah': ah, 'na': len(allow),
                    'blend': round(blend, 1),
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
        oh, ah, ng = p['oh'], p['ah'], p['norm_gap']
        if oh == 6 and ah == 6 and ng >= 2.5:
            u = 2.0
        elif (oh >= 5 and ah >= 5 and ng >= 2.0) or (max(oh, ah) == 6 and min(oh, ah) >= 5):
            u = 1.5
        elif max(oh, ah) >= 5 and min(oh, ah) >= 4:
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
