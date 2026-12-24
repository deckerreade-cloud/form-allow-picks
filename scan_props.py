"""NFL + College Football Player Props scanner (Form L6 + defense-vs-position rank).

Sources:
- Prop lines: The Odds API (requires ODDS_API_KEY env var; free tier = 500 credits/mo)
- Player Form L6: ESPN athlete gamelog (by stat name, most recent 6 games played)
- Defense Allow: opponent's L6 per-game yards/catches allowed to the player's position (QB/RB/WR/TE),
  ranked across the league (1 = stingiest). Projection = player L6 avg x (opp allowed / league avg).

Rules come from walk-forward backtests (2026 NFL Wks 7-16, CFB Wks 7-16, median + mean line proxies):
- Unders carry the edge in both sports (receptions / rush yds / rec yds unders 58-73%).
- Rec Yds and Rush Yds overs lost money; receptions overs only worked in the NFL with Form 5/6+.
- NFL Pass Yds and QBs lost money; CFB Pass Yds unders won (66-69%).
- Form 5/6+ is the strongest signal; gaps >= 3x the minimum underperform (role change already priced in).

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
ESPN_SITE = 'https://site.api.espn.com/apis/site/v2/sports/football'
ESPN_COMMON = 'https://site.web.api.espn.com/apis/common/v3/sports/football'
ODDS_BASE = 'https://api.the-odds-api.com/v4/sports'

# odds market key: (label, min gap, player gamelog stat name, defense allowed metric)
ALL_MARKETS = {
    'player_pass_yds':      ('Pass Yds',   15.0, 'passingYards',   'pass_yds'),
    'player_rush_yds':      ('Rush Yds',    8.0, 'rushingYards',   'rush_yds'),
    'player_reception_yds': ('Rec Yds',     7.0, 'receivingYards', 'rec_yds'),
    'player_receptions':    ('Receptions',  0.8, 'receptions',     'receptions'),
}

SPORTS = {
    'NFL': {
        'path': 'nfl',
        'odds_key': 'americanfootball_nfl',
        'sb_extra': '&limit=100',
        'weeks': [(2, w) for w in range(1, 19)] + [(3, w) for w in range(1, 6)],
        'markets': ('player_rush_yds', 'player_reception_yds', 'player_receptions'),
        'over_markets': ('Receptions',),   # receptions overs only, Form 5/6+
        'qb_markets': (),                  # QBs skipped entirely
        'max_plays': 6,
    },
    'CFB': {
        'path': 'college-football',
        'odds_key': 'americanfootball_ncaaf',
        'sb_extra': '&groups=80&limit=400',
        'weeks': [(2, w) for w in range(1, 17)] + [(3, 1)],
        'markets': ('player_pass_yds', 'player_rush_yds', 'player_reception_yds', 'player_receptions'),
        'over_markets': (),                # unders only
        'qb_markets': ('Pass Yds',),       # QBs only for pass yds unders
        'max_plays': 6,
    },
}

DEF_LABEL = {'pass_yds': 'pass yds', 'rush_yds': 'rush yds', 'rec_yds': 'rec yds', 'receptions': 'catches'}
POS_GROUPS = ('QB', 'RB', 'WR', 'TE')
OVER_MIN_FORM = 5
MAX_NORM_GAP = 3.0
# Price-adjusted backtest: props at -200 or worse were flat-to-losing in both sports (heavy juice eats the edge)
MAX_JUICE = -200

# Props are sized below the main card (1U-3U): 0.25U base -> 1.0U max, adjustments in 0.25U steps
PROP_MIN_U, PROP_MAX_U, PROP_STEP = 0.25, 1.0, 0.25


def norm_pos(pos):
    p = (pos or '').upper()
    if p in ('FB', 'HB'):
        return 'RB'
    return p if p in POS_GROUPS else 'ALL'


def get_json(url, timeout=20):
    req = urllib.request.Request(url, headers=UA)
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        return json.loads(resp.read())


def get_json_headers(url, timeout=20):
    req = urllib.request.Request(url, headers=UA)
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        return json.loads(resp.read()), dict(resp.headers)


def norm_name(s):
    return re.sub(r'[^a-z0-9]', '', (s or '').lower())


def fetch_espn_games(cfg, date_str):
    url = f"{ESPN_SITE}/{cfg['path']}/scoreboard?dates={date_str}{cfg['sb_extra']}"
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


def fetch_roster_map(cfg, team_id):
    try:
        d = get_json(f"{ESPN_SITE}/{cfg['path']}/teams/{team_id}/roster")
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


def fetch_player_games(cfg, athlete_id, stat_name, season=None):
    """[(gameDate, opponent_id, value)] for regular/postseason games, most recent first."""
    url = f"{ESPN_COMMON}/{cfg['path']}/athletes/{athlete_id}/gamelog"
    if season:
        url += f'?season={season}'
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
                    em = meta.get(ev.get('eventId')) or {}
                    rows.append((em.get('gameDate', ''), str((em.get('opponent') or {}).get('id', '')), val))
    rows.sort(key=lambda r: r[0], reverse=True)
    return rows


def fetch_player_h2h(cfg, athlete_id, stat_name, opp_id, season, current_rows=None):
    """Player's stat in every game vs opp_id over the current + previous 3 seasons."""
    rows = list(current_rows or [])
    for yr in (season - 1, season - 2, season - 3):
        rows += fetch_player_games(cfg, athlete_id, stat_name, yr)
    seen, out = set(), []
    for dt, oid, v in sorted(rows, key=lambda r: r[0], reverse=True):
        if oid == str(opp_id) and dt not in seen:
            seen.add(dt)
            out.append((dt[:10], v))
    return out


def apply_prop_h2h(units, agree, n):
    if n < 2:
        return units, (f'H2H n={n} (cite only)' if n == 1 else 'no H2H')
    if agree == n:
        return min(PROP_MAX_U, units + PROP_STEP), f'H2H {agree}/{n} agree → +{PROP_STEP:g}U'
    if agree == 0 or (n >= 3 and agree <= 1):
        return max(PROP_MIN_U, units - PROP_STEP), f'H2H {agree}/{n} fight → -{PROP_STEP:g}U'
    return units, f'H2H {agree}/{n} mixed'


KILL_STATUSES = ('out', 'doubtful', 'injured reserve', 'suspended', 'physically unable to perform')
ABSENT_STATUSES = ('out', 'doubtful', 'injured reserve', 'suspended')

INJ_GROUP = {
    'QB': 'QB', 'RB': 'RB', 'FB': 'RB', 'HB': 'RB', 'WR': 'WR', 'TE': 'TE',
    'CB': 'DB', 'S': 'DB', 'SS': 'DB', 'FS': 'DB', 'DB': 'DB',
    'LB': 'FRONT', 'OLB': 'FRONT', 'ILB': 'FRONT', 'MLB': 'FRONT',
    'DT': 'FRONT', 'DE': 'FRONT', 'NT': 'FRONT', 'DL': 'FRONT', 'EDGE': 'FRONT',
}
# Usage stat options + L6 avg threshold for an injured player to count as a real contributor
# (CFB gamelogs have no targets column, so receptions is the fallback)
USAGE = {
    'QB': [('passingAttempts', 20.0)], 'RB': [('rushingAttempts', 8.0)],
    'WR': [('receivingTargets', 4.0), ('receptions', 2.5)], 'TE': [('receivingTargets', 3.0), ('receptions', 2.0)],
    'DB': [('totalTackles', 2.0)], 'FRONT': [('totalTackles', 2.5)],
}
_usage_cache = {}


def injured_usage(cfg, athlete_id, grp, slate_iso):
    """(is_contributor, is_new_absence): contributor by L6 usage; new if he played within 10 days of the slate."""
    key = (cfg['path'], athlete_id, grp)
    if key in _usage_cache:
        return _usage_cache[key]
    res = (False, False)
    for stat, thr in USAGE[grp]:
        rows = fetch_player_games(cfg, athlete_id, stat)
        if not rows:
            continue
        avg = sum(v for _, _, v in rows[:6]) / len(rows[:6])
        try:
            last = datetime.date.fromisoformat(rows[0][0][:10])
            new = (datetime.date.fromisoformat(slate_iso) - last).days <= 10
        except ValueError:
            new = False
        res = (avg >= thr, new)
        break
    _usage_cache[key] = res
    return res


def injury_adjustment(cfg, p, game_inj, team_abbr, opp_abbr, slate_iso):
    """Net unit adjustment from teammate / opponent absences that are new (not already in the L6)."""
    over = p['side'] == 'O'
    mkt = p['market']
    my_grp = INJ_GROUP.get((p.get('pos') or '').upper(), '')
    receiving = mkt in ('Rec Yds', 'Receptions')
    effects, notes = {}, []
    for aid, (nm, pos, stt, tab) in game_inj.items():
        if aid == p['_aid'] or stt.lower() not in ABSENT_STATUSES:
            continue
        grp = INJ_GROUP.get((pos or '').upper())
        if not grp:
            continue
        mine = tab == team_abbr
        theirs = tab == opp_abbr
        effect = None
        if mine and receiving and grp in ('WR', 'TE'):
            effect = ('target share', +1, f'{tab} {pos} {nm} {stt} → more targets')
        elif mine and receiving and grp == 'QB':
            effect = ('own QB', -1, f'{tab} QB {nm} {stt} → weaker passing')
        elif mine and mkt == 'Rush Yds' and my_grp == 'RB' and grp == 'RB':
            effect = ('carry share', +1, f'{tab} RB {nm} {stt} → more carries')
        elif mine and mkt == 'Receptions' and my_grp == 'RB' and grp == 'RB':
            effect = ('target share', +1, f'{tab} RB {nm} {stt} → more backfield targets')
        elif mine and mkt == 'Pass Yds' and grp in ('WR', 'TE'):
            effect = ('weapons', -1, f'{tab} {pos} {nm} {stt} → fewer weapons')
        elif theirs and grp == 'DB' and (receiving or mkt == 'Pass Yds'):
            effect = ('opp secondary', +1, f'{tab} {pos} {nm} {stt} → weaker coverage')
        elif theirs and grp == 'FRONT' and mkt == 'Rush Yds':
            effect = ('opp front', +1, f'{tab} {pos} {nm} {stt} → weaker run D')
        if not effect:
            continue
        contributor, new = injured_usage(cfg, aid, grp, slate_iso)
        if not contributor:
            continue
        cat, sign, text = effect
        if not new:
            notes.append(f'{text.split(" → ")[0]} (already out, in L6)')
            continue
        sign = sign if over else -sign
        if cat not in effects:
            effects[cat] = sign
            notes.append(f"{text} {'+' if sign > 0 else '-'}{PROP_STEP:g}U")
    net = max(-2 * PROP_STEP, min(2 * PROP_STEP, PROP_STEP * sum(effects.values())))
    return net, notes


def fetch_game_injuries(cfg, event_id):
    """{athlete_id: (name, pos, status, team_abbr)} from the ESPN game summary injury report."""
    try:
        s = get_json(f"{ESPN_SITE}/{cfg['path']}/summary?event={event_id}")
    except Exception:
        return {}
    out = {}
    for t in s.get('injuries') or []:
        tab = (t.get('team') or {}).get('abbreviation', '')
        for i in t.get('injuries') or []:
            ath = i.get('athlete') or {}
            if ath.get('id'):
                out[str(ath['id'])] = (ath.get('displayName', ''), (ath.get('position') or {}).get('abbreviation', ''), i.get('status', ''), tab)
    return out


def build_defense_table(cfg, season):
    """Per team: L6 avg allowed per (metric, position), ranked across the league (1 = stingiest).

    Built from weekly scoreboards (CFB team schedules are empty in the ESPN API) so both sports share one path.
    """
    def week(item):
        stype, wk = item
        url = f"{ESPN_SITE}/{cfg['path']}/scoreboard?seasontype={stype}&week={wk}&dates={season}{cfg['sb_extra']}"
        try:
            evs = get_json(url).get('events') or []
        except Exception:
            return []
        out = []
        for ev in evs:
            c = (ev.get('competitions') or [{}])[0]
            if c.get('status', {}).get('type', {}).get('completed'):
                out.append((ev.get('date', ''), ev['id'], [str(x['team']['id']) for x in c.get('competitors', [])]))
        return out

    with ThreadPoolExecutor(12) as ex:
        evs = [e for res in ex.map(week, cfg['weeks']) for e in res]
    evs = sorted({e[1]: e for e in evs}.values())
    by_team = {}
    for dt, eid, tids in evs:
        for t in tids:
            by_team.setdefault(t, []).append((dt, eid))
    last6 = {t: [eid for _, eid in sorted(v)[-6:]] for t, v in by_team.items()}

    with ThreadPoolExecutor(16) as ex:
        rosters = list(ex.map(lambda t: fetch_roster_map(cfg, t), list(by_team)))
    pos_by_id, all_roster = {}, {}
    for rm in rosters:
        all_roster.update(rm)
        for info in rm.values():
            pos_by_id[info['id']] = norm_pos(info['pos'])

    def box(eid):
        try:
            s = get_json(f"{ESPN_SITE}/{cfg['path']}/summary?event={eid}")
        except Exception:
            return eid, {}
        out = {}
        for blk in (s.get('boxscore') or {}).get('players') or []:
            tid = str((blk.get('team') or {}).get('id'))
            totals = {}
            for st in blk.get('statistics') or []:
                cname = (st.get('name') or '').lower()
                if cname not in ('passing', 'rushing', 'receiving'):
                    continue
                labels = [k.upper() for k in (st.get('labels') or [])]
                cols = []
                if cname == 'passing' and 'YDS' in labels:
                    cols.append(('pass_yds', labels.index('YDS')))
                elif cname == 'rushing' and 'YDS' in labels:
                    cols.append(('rush_yds', labels.index('YDS')))
                elif cname == 'receiving':
                    if 'YDS' in labels:
                        cols.append(('rec_yds', labels.index('YDS')))
                    if 'REC' in labels:
                        cols.append(('receptions', labels.index('REC')))
                for ath in st.get('athletes') or []:
                    aid = str((ath.get('athlete') or {}).get('id') or '')
                    pos = pos_by_id.get(aid, 'ALL')
                    arr = ath.get('stats') or []
                    for mkey, idx in cols:
                        if idx < len(arr):
                            try:
                                val = float(str(arr[idx]).replace(',', ''))
                            except ValueError:
                                continue
                            totals[(mkey, pos)] = totals.get((mkey, pos), 0.0) + val
                            totals[(mkey, 'ALL')] = totals.get((mkey, 'ALL'), 0.0) + val
            out[tid] = totals
        return eid, out

    all_eids = sorted({e for v in last6.values() for e in v})
    with ThreadPoolExecutor(20) as ex:
        boxes = dict(ex.map(box, all_eids))

    metrics = ('pass_yds', 'rush_yds', 'rec_yds', 'receptions')
    pos_keys = POS_GROUPS + ('ALL',)
    table = {}
    for tid, eids in last6.items():
        games = [next((v for k, v in (boxes.get(eid) or {}).items() if k != tid), None) for eid in eids]
        games = [g for g in games if g is not None]
        if len(games) < 4:
            continue
        table[tid] = {(m, pos): sum(g.get((m, pos), 0.0) for g in games) / len(games) for m in metrics for pos in pos_keys}

    ranks = {}
    for m in metrics:
        for pos in pos_keys:
            order = sorted(table, key=lambda t: table[t][(m, pos)])
            lg = sum(table[t][(m, pos)] for t in table) / len(table) if table else 0.0
            for i, t in enumerate(order, 1):
                ranks.setdefault(t, {})[(m, pos)] = (i, table[t][(m, pos)], lg)
    return ranks, all_roster


DIAG = {}


def et_date_of(iso):
    # Odds API commence_time is UTC; game-day matching uses the Eastern date (late-night ET games are next day UTC)
    try:
        dt = datetime.datetime.fromisoformat((iso or '').replace('Z', '+00:00'))
        return dt.astimezone(ZoneInfo('America/New_York')).strftime('%Y-%m-%d')
    except Exception:
        return ''


def fetch_odds_api_props(sport, cfg, api_key, date_iso):
    base = f"{ODDS_BASE}/{cfg['odds_key']}"
    diag = DIAG.setdefault(sport, {})
    try:
        events = get_json(f'{base}/events?apiKey={urllib.parse.quote(api_key)}')
    except Exception as e:
        diag['error'] = f'events request failed: {type(e).__name__} {e}'[:300]
        return []
    todays = [ev for ev in events if et_date_of(ev.get('commence_time')) == date_iso]
    diag['events_on_date'] = [f"{ev.get('away_team')} @ {ev.get('home_team')}" for ev in todays]
    mkts = ','.join(cfg['markets'])
    props = []
    for ev in todays:
        url = f"{base}/events/{ev['id']}/odds?apiKey={urllib.parse.quote(api_key)}&regions=us&markets={mkts}&oddsFormat=american"
        try:
            od, hdrs = get_json_headers(url)
        except Exception as e:
            diag['error'] = f'odds request failed: {type(e).__name__} {e}'[:300]
            continue
        rem = hdrs.get('x-requests-remaining') or hdrs.get('X-Requests-Remaining')
        if rem is not None:
            DIAG['credits_remaining'] = rem
        diag['bookmakers'] = diag.get('bookmakers', 0) + len(od.get('bookmakers') or [])
        # Line from the first book that posts the prop; best price per side across books at that same line
        seen = {}
        for bm in od.get('bookmakers') or []:
            for m in bm.get('markets') or []:
                mkey = m.get('key')
                if mkey not in cfg['markets']:
                    continue
                for oc in m.get('outcomes') or []:
                    pname = oc.get('description') or ''
                    side = (oc.get('name') or '').upper()
                    pt = oc.get('point')
                    if not pname or pt is None or side not in ('OVER', 'UNDER'):
                        continue
                    k = (norm_name(pname), mkey)
                    if k not in seen:
                        seen[k] = {'player': pname, 'market_key': mkey, 'line': float(pt), 'book': bm.get('title', ''), 'prices': {}}
                    rec = seen[k]
                    if float(pt) != rec['line'] or oc.get('price') is None:
                        continue
                    price = int(oc['price'])
                    cur = rec['prices'].get(side[0])
                    if cur is None or american_to_decimal(price) > american_to_decimal(cur[0]):
                        rec['prices'][side[0]] = (price, bm.get('title', ''))
        props.extend(seen.values())
    return props


def american_to_decimal(o):
    return 1 + (100 / -o if o < 0 else o / 100)


def base_units(oh, st):
    # Base 0.25U (Form 4/6); Form drives the upgrades, a top-7-equivalent defense matchup (strength >= 0.8) adds the top tiers
    if oh == 6 and st >= 0.8:
        return 1.0
    if oh >= 5 and st >= 0.8:
        return 0.75
    if oh >= 5:
        return 0.5
    return 0.25


def scan_sport(sport, cfg, api_key, date_str):
    date_iso = f"{date_str[:4]}-{date_str[4:6]}-{date_str[6:]}"
    espn_games = fetch_espn_games(cfg, date_str)
    if not espn_games:
        return 'no_games', [], []
    raw_props = fetch_odds_api_props(sport, cfg, api_key, date_iso)
    if not raw_props:
        return 'no_lines', [], []

    season = int(date_str[:4]) if int(date_str[4:6]) >= 8 else int(date_str[:4]) - 1
    defense, all_roster = build_defense_table(cfg, season)
    if not defense:
        DIAG.setdefault(sport, {})['error'] = 'defense table unavailable'
        return 'no_lines', [], []
    n_teams = len(defense)

    team_ids = {str(g['h']['id']) for g in espn_games} | {str(g['a']['id']) for g in espn_games}
    missing = [t for t in team_ids if not any(v['team_id'] == t for v in all_roster.values())]
    if missing:
        with ThreadPoolExecutor(8) as ex:
            for rm in ex.map(lambda t: fetch_roster_map(cfg, t), missing):
                all_roster.update(rm)
    roster = {k: v for k, v in all_roster.items() if v['team_id'] in team_ids}

    game_by_team = {}
    for g in espn_games:
        game_by_team[str(g['h']['id'])] = (g, str(g['a']['id']), g['h']['displayName'], g['a']['displayName'])
        game_by_team[str(g['a']['id'])] = (g, str(g['h']['id']), g['a']['displayName'], g['h']['displayName'])

    with ThreadPoolExecutor(6) as ex:
        inj_by_game = dict(zip([g['id'] for g in espn_games], ex.map(lambda e: fetch_game_injuries(cfg, e), [g['id'] for g in espn_games])))
    killed, killed_seen = [], set()

    diag = DIAG.setdefault(sport, {})
    diag.update({'raw_props': len(raw_props), 'matched': 0, 'with_l6': 0, 'unmatched_sample': []})
    cands = []
    for rp in raw_props:
        ath = roster.get(norm_name(rp['player']))
        if not ath or ath['team_id'] not in game_by_team:
            if len(diag['unmatched_sample']) < 8:
                diag['unmatched_sample'].append(rp['player'])
            continue
        diag['matched'] += 1
        g, opp_id, team_name, opp_name = game_by_team[ath['team_id']]
        label, min_gap, stat_name, def_metric = ALL_MARKETS[rp['market_key']]
        pos_grp = norm_pos(ath['pos'])
        if pos_grp == 'QB' and label not in cfg['qb_markets']:
            continue
        inj = inj_by_game.get(g['id'], {}).get(ath['id'])
        inj_status = (inj[2] if inj else '')
        if inj_status.lower() in KILL_STATUSES:
            if ath['name'] not in killed_seen:
                killed_seen.add(ath['name'])
                killed.append(f"{sport} {ath['name']} ({ath['pos']}) — {inj_status}")
            continue
        dd = defense.get(opp_id)
        if not dd:
            continue
        cur_rows = fetch_player_games(cfg, ath['id'], stat_name)
        own = [v for _, _, v in cur_rows[:6]]
        if len(own) < 4:
            continue
        diag['with_l6'] += 1
        rank, allowed, lg = dd.get((def_metric, pos_grp)) or dd[(def_metric, 'ALL')]
        factor = max(0.75, min(1.25, allowed / lg)) if lg > 0 else 1.0
        avg_own = sum(own) / len(own)
        proj = avg_own * factor
        line = rp['line']
        need_o = 4 if len(own) >= 6 else 3

        for side in ('O', 'U'):
            oh = sum(1 for v in own if (v > line if side == 'O' else v < line))
            if side == 'O' and (label not in cfg['over_markets'] or oh < OVER_MIN_FORM):
                continue
            # Overs need a bottom-half defense, unders a top-half defense
            allow_ok = rank > n_teams / 2 if side == 'O' else rank <= n_teams / 2
            strength = (rank - 1) / (n_teams - 1) if side == 'O' else (n_teams - rank) / (n_teams - 1)
            gap = (proj - line) if side == 'O' else (line - proj)
            price_book = rp.get('prices', {}).get(side)
            odds = price_book[0] if price_book else None
            if odds is not None and odds <= MAX_JUICE:
                continue
            if oh >= need_o and allow_ok and min_gap <= gap < MAX_NORM_GAP * min_gap:
                cands.append({
                    'odds': odds,
                    'sport': sport,
                    'player': ath['name'],
                    'pos': ath['pos'],
                    'pos_grp': pos_grp,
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
                    'book': price_book[1] if price_book else rp['book'],
                    'inj_status': inj_status,
                    '_aid': ath['id'], '_stat': stat_name, '_opp': opp_id, '_rows': cur_rows,
                    '_gid': g['id'],
                    '_team_abbr': ((g['h'] if str(g['h']['id']) == ath['team_id'] else g['a']).get('abbreviation', ''),
                                   (g['a'] if str(g['h']['id']) == ath['team_id'] else g['h']).get('abbreviation', '')),
                })

    diag['candidates'] = len(cands)
    cands.sort(key=lambda x: (-x['oh'], -x['strength'], -x['norm_gap']))
    used_players, plays = set(), []
    for p in cands:
        if p['player'] in used_players:
            continue
        used_players.add(p['player'])
        u = base_units(p['oh'], p['strength'])
        # H2H: player's history vs this opponent (current + prior 3 seasons)
        h2h = fetch_player_h2h(cfg, p['_aid'], p['_stat'], p['_opp'], season, p['_rows'])
        agree = sum(1 for _, v in h2h if (v > p['line'] if p['side'] == 'O' else v < p['line']))
        u, h2h_note = apply_prop_h2h(u, agree, len(h2h))
        p['h2h'] = [f"{dt} {v:g}" for dt, v in h2h[:5]]
        p['h2h_note'] = h2h_note
        # Teammate / opponent absences shift opportunity (e.g. WR2 out → WR1 upgrade)
        team_abbr, opp_abbr = p['_team_abbr']
        adj, notes = injury_adjustment(cfg, p, inj_by_game.get(p['_gid'], {}), team_abbr, opp_abbr, date_iso)
        u = max(PROP_MIN_U, min(PROP_MAX_U, u + adj))
        p['inj_adj'] = adj
        p['inj_notes'] = notes[:5]
        for k in ('_aid', '_stat', '_opp', '_rows', '_gid', '_team_abbr'):
            p.pop(k, None)
        p['units'] = u
        plays.append(p)
        if len(plays) >= cfg['max_plays']:
            break

    plays.sort(key=lambda x: (-x['units'], -x['norm_gap']))
    return 'ok', plays, killed


def run_prop_scan(date_str, sports=None):
    api_key = (os.environ.get('ODDS_API_KEY') or '').strip()
    if not api_key:
        return {'date': date_str, 'status': 'missing_key', 'plays': []}
    plays, killed, statuses = [], [], {}
    for sport in sports or SPORTS:
        st, sp_plays, sp_killed = scan_sport(sport, SPORTS[sport], api_key, date_str)
        statuses[sport] = st
        plays += sp_plays
        killed += sp_killed
    vals = set(statuses.values())
    status = 'ok' if 'ok' in vals else ('no_lines' if 'no_lines' in vals else 'no_games')
    return {'date': date_str, 'status': status, 'sport_status': statuses, 'plays': plays, 'killed': killed}


def main():
    now = datetime.datetime.now(ZoneInfo('America/New_York'))
    args = sys.argv[1:]
    out_path = OUT_JSON
    if '--out' in args:
        i = args.index('--out')
        out_path = os.path.join(HERE, args[i + 1]) if not os.path.isabs(args[i + 1]) else args[i + 1]
        args = args[:i] + args[i + 2:]
    date_str = args[0] if args else now.strftime('%Y%m%d')
    res = run_prop_scan(date_str)
    if DIAG:
        res['diag'] = DIAG
    os.makedirs(os.path.dirname(out_path), exist_ok=True)
    with open(out_path, 'w') as f:
        json.dump(res, f, indent=2)
    print(f"scan_props: {date_str} status={res['status']} sports={res.get('sport_status')} plays={len(res['plays'])}")
    if DIAG:
        print(f"diag: {json.dumps(DIAG)}")


if __name__ == '__main__':
    main()
