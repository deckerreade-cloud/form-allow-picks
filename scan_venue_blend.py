import datetime
import json
import math
import os
import sys
import urllib.parse
import urllib.request
from concurrent.futures import ThreadPoolExecutor

UA = {'User-Agent': 'Mozilla/5.0'}
CFG = {
    # NFL: 1.5x min gaps (2.25 TT / 3.0 GAME), drop Game Total Overs, kill H2H fights (2021-26 holdout backtest)
    # NFL card also requires a spread of 3 or less and week 10 or later.
    'NFL': ('football/nfl', 2.25, 3.0, '&limit=100'),
    'CBB': ('basketball/mens-college-basketball', 2.5, 3.0, '&groups=50&limit=400'),
    # CFB: game totals only (12/2-12/19 backtest: team totals lost, game totals won). None = no team totals.
    'CFB': ('football/college-football', None, 3.0, '&groups=80&limit=400'),
}
# Same week count as the backtest: days since the season's first game, in 7-day blocks, plus 1.
NFL_MAX_SPREAD = 3.0
NFL_MIN_WEEK = 10
_NFL_FIRST_GAME = {}
KEY_POS = {'QB', 'RB', 'WR', 'TE', 'OT', 'G', 'C', 'DE', 'LB', 'CB', 'S', 'DT'}

# NFL 1st-quarter game-total Unders only (2021-26 backtest: 60.6%, positive train + holdout).
# 1Q team totals are not scanned: the book we can bet does not post them.
# 1Q Overs, 1Q/1H spreads and 1H totals lost money and are not scanned.
Q1_SHARE = 0.192            # share of full-game points scored in Q1 (used only when no book line is posted)
Q1_TT_GAP, Q1_GT_GAP = 1.0, 1.5
Q1_MAX_JUICE = -120
Q1_MAX_PLAYS = 3
ODDS_BASE = 'https://api.the-odds-api.com/v4/sports/americanfootball_nfl'


def get(url):
    req = urllib.request.Request(url, headers=UA)
    return json.loads(urllib.request.urlopen(req, timeout=25).read())


def nfl_season_for(date_str):
    year, month = int(date_str[:4]), int(date_str[4:6])
    return year if month >= 8 else year - 1


def nfl_week(date_str):
    """Backtest week: (slate date - first game date).days // 7 + 1. First date uses the same fixed -5h shift."""
    season = nfl_season_for(date_str)
    if season not in _NFL_FIRST_GAME:
        sb = get(
            f'https://site.api.espn.com/apis/site/v2/sports/football/nfl/scoreboard'
            f'?dates={season}&seasontype=2&week=1&limit=50'
        )
        first = None
        for ev in sb.get('events') or []:
            ko = datetime.datetime.fromisoformat(ev['date'].replace('Z', '+00:00'))
            et = (ko - datetime.timedelta(hours=5)).date()
            first = et if first is None or et < first else first
        if first is None:
            raise RuntimeError(f'no NFL week 1 games for {season}')
        _NFL_FIRST_GAME[season] = first
    slate = datetime.date(int(date_str[:4]), int(date_str[4:6]), int(date_str[6:]))
    return (slate - _NFL_FIRST_GAME[season]).days // 7 + 1


def nfl_game_allowed(date_str, spread):
    return spread <= NFL_MAX_SPREAD and nfl_week(date_str) >= NFL_MIN_WEEK


def sv(x):
    s = x.get('score')
    if isinstance(s, dict):
        s = s.get('value')
    try:
        return int(float(s))
    except Exception:
        return None


def fetch_logs(path, tid, before_date=None):
    """Completed games before the slate date. A game already played today must not enter the form sample."""
    from zoneinfo import ZoneInfo
    out = []
    try:
        evs = get(f'https://site.api.espn.com/apis/site/v2/sports/{path}/teams/{tid}/schedule').get('events') or []
    except Exception:
        return out
    for ev in evs:
        c = ev['competitions'][0]
        if not c['status']['type'].get('completed'):
            continue
        me = [x for x in c['competitors'] if x['team']['id'] == tid]
        op = [x for x in c['competitors'] if x['team']['id'] != tid]
        if not me or not op:
            continue
        gf, ga = sv(me[0]), sv(op[0])
        if gf is None or ga is None:
            continue
        et = datetime.datetime.fromisoformat(ev['date'].replace('Z', '+00:00')).astimezone(ZoneInfo('America/New_York'))
        if before_date and et.strftime('%Y%m%d') >= before_date:
            continue
        out.append({'d': et.strftime('%Y-%m-%d'), 'ha': me[0]['homeAway'], 'gf': gf, 'ga': ga})
    out.sort(key=lambda x: x['d'])
    return out


def cfb_scoreboard_logs(path, date_str):
    """CFB game logs built from daily scoreboards (the 2026 team schedule endpoint returns no games)."""
    end = datetime.datetime.strptime(date_str, '%Y%m%d').date()
    start = datetime.date(end.year if end.month >= 8 else end.year - 1, 8, 20)
    days = [(start + datetime.timedelta(i)).strftime('%Y%m%d') for i in range((end - start).days)]

    def one(d):
        try:
            return get(f'https://site.api.espn.com/apis/site/v2/sports/{path}/scoreboard?dates={d}&groups=80&limit=400').get('events') or []
        except Exception:
            return []

    with ThreadPoolExecutor(16) as ex:
        boards = list(ex.map(one, days))
    logs = {}
    for evs in boards:
        for ev in evs:
            c = ev['competitions'][0]
            if not c['status']['type'].get('completed'):
                continue
            tm = {x['homeAway']: x for x in c['competitors']}
            if 'home' not in tm or 'away' not in tm:
                continue
            hp, ap = sv(tm['home']), sv(tm['away'])
            if hp is None or ap is None:
                continue
            hid, aid = tm['home']['team']['id'], tm['away']['team']['id']
            d = ev['date'][:10]
            logs.setdefault(hid, []).append({'d': d, 'ha': 'home', 'gf': hp, 'ga': ap})
            logs.setdefault(aid, []).append({'d': d, 'ha': 'away', 'gf': ap, 'ga': hp})
    for v in logs.values():
        v.sort(key=lambda x: x['d'])
    return logs


def nfl_q1_logs(date_str):
    """Per-team 1st-quarter points for/against this season from weekly scoreboards (schedule has no linescores)."""
    d = datetime.datetime.strptime(date_str, '%Y%m%d').date()
    season = d.year if d.month >= 8 else d.year - 1
    tasks = [(2, w) for w in range(1, 19)] + [(3, w) for w in range(1, 6)]

    def one(t):
        st, wk = t
        try:
            return get(f'https://site.api.espn.com/apis/site/v2/sports/football/nfl/scoreboard?dates={season}&seasontype={st}&week={wk}&limit=50').get('events') or []
        except Exception:
            return []

    with ThreadPoolExecutor(12) as ex:
        boards = list(ex.map(one, tasks))
    logs = {}
    for evs in boards:
        for ev in evs:
            c = ev['competitions'][0]
            if not c['status']['type'].get('completed') or ev['date'][:10].replace('-', '') >= date_str:
                continue
            tm = {x['homeAway']: x for x in c['competitors']}
            if 'home' not in tm or 'away' not in tm:
                continue
            hl, al = tm['home'].get('linescores') or [], tm['away'].get('linescores') or []
            if not hl or not al:
                continue
            hq, aq = float(hl[0].get('value', 0)), float(al[0].get('value', 0))
            dt = ev['date'][:10]
            logs.setdefault(tm['home']['team']['id'], []).append({'d': dt, 'ha': 'home', 'gf': hq, 'ga': aq})
            logs.setdefault(tm['away']['team']['id'], []).append({'d': dt, 'ha': 'away', 'gf': aq, 'ga': hq})
    for v in logs.values():
        v.sort(key=lambda x: x['d'])
    return logs


def american_dec(o):
    return 1 + (100 / -o if o < 0 else o / 100)


def fetch_q1_lines(date_str):
    """Book 1Q game totals and team totals from The Odds API, keyed by home team name. Empty without ODDS_API_KEY."""
    key = (os.environ.get('ODDS_API_KEY') or '').strip()
    if not key:
        return {}
    date_iso = f"{date_str[:4]}-{date_str[4:6]}-{date_str[6:]}"
    try:
        events = get(f"{ODDS_BASE}/events?apiKey={urllib.parse.quote(key)}")
    except Exception:
        return {}
    from zoneinfo import ZoneInfo
    out = {}
    for ev in events:
        try:
            et = datetime.datetime.fromisoformat(ev['commence_time'].replace('Z', '+00:00')).astimezone(ZoneInfo('America/New_York'))
        except Exception:
            continue
        if et.strftime('%Y-%m-%d') != date_iso:
            continue
        od = None
        for mkts in ('totals_q1',):
            try:
                od = get(f"{ODDS_BASE}/events/{ev['id']}/odds?apiKey={urllib.parse.quote(key)}&regions=us&markets={mkts}&oddsFormat=american")
                break
            except Exception:
                continue
        if not od:
            continue
        rec = {'game': None, 'teams': {}}
        for bm in od.get('bookmakers') or []:
            for m in bm.get('markets') or []:
                for oc in m.get('outcomes') or []:
                    if (oc.get('name') or '').upper() != 'UNDER' or oc.get('point') is None or oc.get('price') is None:
                        continue
                    cand = (float(oc['point']), int(oc['price']), bm.get('title', ''))
                    better = lambda cur: cur is None or (cand[0] == cur[0] and american_dec(cand[1]) > american_dec(cur[1]))
                    if m.get('key') == 'totals_q1' and better(rec['game']):
                        rec['game'] = cand
        out[ev.get('home_team', '')] = rec
    return out


def scan_nfl_q1(date_str, games):
    """1Q game-total Under candidates using L6 1Q scoring. Team totals are skipped (not posted where we bet)."""
    if not games:
        return [], []
    logs = nfl_q1_logs(date_str)
    lines = fetch_q1_lines(date_str)
    rhalf = lambda x: math.floor(x) + 0.5
    avg = lambda v: sum(v) / len(v)
    plays, notes = [], []
    for g in games:
        h, a = g['h'], g['a']
        hl, al = logs.get(h['id'], []), logs.get(a['id'], [])
        if len(hl) < 4 or len(al) < 4 or g['sp'] > 20:
            continue
        matchup = f"{a['abbreviation']} @ {h['abbreviation']}"
        a_own, _ = venue_slice(al, 'away')
        h_own, _ = venue_slice(hl, 'home')
        a_gf, a_ga = [x['gf'] for x in a_own], [x['ga'] for x in a_own]
        h_gf, h_ga = [x['gf'] for x in h_own], [x['ga'] for x in h_own]
        a_bl = (avg(a_gf) + avg(h_ga)) / 2
        h_bl = (avg(h_gf) + avg(a_ga)) / 2
        book = lines.get(h.get('displayName', ''), {})
        base = {
            'sport': 'NFL', 'event_id': g['id'], 'matchup': matchup, 'time': g['t'],
            'hid': h['id'], 'aid': a['id'], 'hab': h['abbreviation'], 'aab': a['abbreviation'],
            'side': 'U', 'iso': g['iso'], 'aname': a.get('displayName') or a['abbreviation'],
            'hname': h.get('displayName') or h['abbreviation'], 'tot': g['tot'], 'hs': g['hs'],
        }

        def price_ok(bk, label):
            if bk and bk[1] < Q1_MAX_JUICE:
                notes.append(f"{label} ({matchup}) — skipped: {bk[1]:+d} worse than {Q1_MAX_JUICE}")
                return False
            return True

        if len(al) >= 6 and len(hl) >= 6:
            bk = book.get('game')
            line = bk[0] if bk else rhalf(g['tot'] * Q1_SHARE)
            a_gt = [x['gf'] + x['ga'] for x in al[-6:]]
            h_gt = [x['gf'] + x['ga'] for x in hl[-6:]]
            proj = a_bl + h_bl
            oh, ah = hits(a_gt, line, 'U'), hits(h_gt, line, 'U')
            gap = line - proj
            if oh >= 4 and ah >= 4 and gap >= Q1_GT_GAP:
                label = f"{matchup} 1Q U{line:g}"
                if price_ok(bk, label):
                    plays.append({**base, 'market': 'Q1GAME', 'team': 'GAME', 'target_id': 'GAME', 'line': line,
                                  'play': label, 'oh': oh, 'no': 6, 'ah': ah, 'na': 6, 'blend': proj, 'gap': gap,
                                  'odds': bk[1] if bk else None, 'book': bk[2] if bk else '',
                                  'est_line': not bk, 'team_name': '1Q game total'})

    # One 1Q play per game (largest gap relative to its minimum), flat 1U
    plays.sort(key=lambda p: -(p['gap'] / Q1_GT_GAP))
    used, final = set(), []
    for p in plays:
        if p['event_id'] in used:
            notes.append(f"{p['play']} (de-nested; stronger 1Q play in {p['matchup']})")
            continue
        used.add(p['event_id'])
        p.update({'units': 1.0, 'base_u': 1.0, 'h2h_note': 'H2H n/a (1Q)', 'wx': '', 'inj': []})
        final.append(p)
    return final[:Q1_MAX_PLAYS], notes


def venue_slice(lg, ha):
    xs = [x for x in lg if x['ha'] == ha]
    return (xs[-6:], 'site') if len(xs) >= 4 else (lg[-6:], 'all')


def hits(vals, line, side):
    return sum(1 for v in vals if (v > line if side == 'O' else v < line))


def need_hits(vals):
    return 4 if len(vals) >= 6 else 3


def fetch_h2h(path, hid, aid, target_id, line, side, seasons=(2026, 2025, 2024)):
    meets = set()
    for season in seasons:
        try:
            js = get(f'https://site.api.espn.com/apis/site/v2/sports/{path}/teams/{hid}/schedule?season={season}')
        except Exception:
            continue
        for ev in js.get('events') or []:
            c = ev['competitions'][0]
            if not c['status']['type'].get('completed'):
                continue
            cs = {x['team']['id']: sv(x) for x in c['competitors']}
            if aid in cs and None not in cs.values():
                val = sum(cs.values()) if target_id == 'GAME' else cs.get(target_id)
                if val is not None:
                    meets.add((ev['date'][:10], val))
    m = sorted(meets)[-4:]
    n = len(m)
    agree = sum(1 for _, v in m if (v > line if side == 'O' else v < line))
    return m, agree, n


def apply_h2h(base_u, agree, n, extreme=False):
    if n < 2:
        note = f'H2H n={n} (cite only)' if n == 1 else 'no H2H'
        return base_u, note
    if n == 2:
        if agree == 2:
            return base_u, 'H2H 2/2 agree (n=2 cite only)'
        if agree == 0:
            return max(0.5, base_u - 0.5), 'H2H 0/2 fight → -0.5U'
        return base_u, 'H2H 1/2 mixed'
    # n >= 3
    if agree == 0:
        return min(1.0, base_u), f'H2H 0/{n} strong fight → 1U cap'
    if agree <= 1:
        return max(0.5, base_u - 0.5), f'H2H {agree}/{n} fight → -0.5U'
    if agree >= n - 1:
        cap = 4.0 if extreme else 3.0
        return min(cap, base_u + 0.5), f'H2H {agree}/{n} agree → +0.5U'
    return base_u, f'H2H {agree}/{n} mixed'


_GEO_CACHE = {}
_US_STATES = {
    'AL': 'Alabama', 'AK': 'Alaska', 'AZ': 'Arizona', 'AR': 'Arkansas', 'CA': 'California',
    'CO': 'Colorado', 'CT': 'Connecticut', 'DE': 'Delaware', 'FL': 'Florida', 'GA': 'Georgia',
    'HI': 'Hawaii', 'ID': 'Idaho', 'IL': 'Illinois', 'IN': 'Indiana', 'IA': 'Iowa',
    'KS': 'Kansas', 'KY': 'Kentucky', 'LA': 'Louisiana', 'ME': 'Maine', 'MD': 'Maryland',
    'MA': 'Massachusetts', 'MI': 'Michigan', 'MN': 'Minnesota', 'MS': 'Mississippi', 'MO': 'Missouri',
    'MT': 'Montana', 'NE': 'Nebraska', 'NV': 'Nevada', 'NH': 'New Hampshire', 'NJ': 'New Jersey',
    'NM': 'New Mexico', 'NY': 'New York', 'NC': 'North Carolina', 'ND': 'North Dakota', 'OH': 'Ohio',
    'OK': 'Oklahoma', 'OR': 'Oregon', 'PA': 'Pennsylvania', 'RI': 'Rhode Island', 'SC': 'South Carolina',
    'SD': 'South Dakota', 'TN': 'Tennessee', 'TX': 'Texas', 'UT': 'Utah', 'VT': 'Vermont',
    'VA': 'Virginia', 'WA': 'Washington', 'WV': 'West Virginia', 'WI': 'Wisconsin', 'WY': 'Wyoming',
    'DC': 'District of Columbia',
}


def fetch_open_meteo_window(venue, kickoff_iso):
    """Fetch 3-hour game-window precipitation amount (in), snow (in), and max wind gust (mph) via Open-Meteo."""
    if not kickoff_iso:
        return None
    addr = (venue or {}).get('address') or {}
    city = (addr.get('city') or '').strip()
    state = (addr.get('state') or '').strip()
    if not city:
        return None
    key = (city, state)
    if key not in _GEO_CACHE:
        try:
            q = urllib.parse.quote(city)
            g = get(f'https://geocoding-api.open-meteo.com/v1/search?name={q}&count=10&language=en&format=json')
            results = g.get('results') or []
            state_full = _US_STATES.get(state.upper(), state).lower()
            hit = next((r for r in results if r.get('country_code') == 'US' and (r.get('admin1') or '').lower() == state_full), None)
            if not hit and results:
                hit = next((r for r in results if r.get('country_code') == 'US'), results[0])
            _GEO_CACHE[key] = (hit['latitude'], hit['longitude']) if hit else None
        except Exception:
            _GEO_CACHE[key] = None
    coords = _GEO_CACHE[key]
    if not coords:
        return None
    try:
        dt = datetime.datetime.fromisoformat(kickoff_iso.replace('Z', '+00:00'))
        # 3-hour game window: kickoff hour through kickoff + 3h
        want = {(dt + datetime.timedelta(hours=h)).strftime('%Y-%m-%dT%H:00') for h in range(4)}
        lat, lon = coords
        url = (f'https://api.open-meteo.com/v1/forecast?latitude={lat}&longitude={lon}'
               f'&hourly=precipitation,snowfall,wind_gusts_10m&precipitation_unit=inch&wind_speed_unit=mph'
               f'&timezone=UTC&forecast_days=4')
        data = get(url)
        h = data.get('hourly') or {}
        times = h.get('time') or []
        precs = h.get('precipitation') or []
        snows = h.get('snowfall') or []
        gusts = h.get('wind_gusts_10m') or []
        p_vals, s_vals, g_vals = [], [], []
        for t, pv, sv, gv in zip(times, precs, snows, gusts):
            if t in want:
                if pv is not None:
                    p_vals.append(float(pv))
                if sv is not None:
                    s_vals.append(float(sv))
                if gv is not None:
                    g_vals.append(float(gv))
        if not p_vals and not g_vals:
            return None
        return {
            'total_in': round(sum(p_vals), 3),
            'peak_in_hr': round(max(p_vals), 3) if p_vals else 0.0,
            'snow_in': round(sum(s_vals), 2),
            'max_gust': round(max(g_vals), 1) if g_vals else 0.0,
        }
    except Exception:
        return None


def classify_weather(venue, w, om=None):
    """Return (wx_str, severity, reason) where severity is 'indoor'|'clear'|'moderate'|'severe'.

    Uses actual Open-Meteo precipitation amount (in) over the 3-hour game window when available,
    falling back to ESPN precip% when Open-Meteo is unavailable.
    """
    if venue.get('indoor'):
        return f"dome ({venue.get('fullName', '')})", 'indoor', ''
    parts = []
    cond = str(w.get('displayValue') or w.get('conditionId') or '').strip()
    if cond.isdigit():  # ESPN sometimes sends a numeric condition code instead of text
        cond = ''
    cond_l = cond.lower()
    temp = w.get('temperature')
    espn_gust = w.get('gust')
    precip_pct = w.get('precipitation')
    gust = max(float(espn_gust or 0), float((om or {}).get('max_gust') or 0)) or None
    if cond:
        parts.append(cond)
    if temp is not None:
        parts.append(f"{temp}F")
    if gust:
        parts.append(f"gust {gust:.0f}mph")
    if om is not None:
        parts.append(f"rain {om['total_in']:.2f}in (pk {om['peak_in_hr']:.2f}/hr)")
        if om.get('snow_in', 0) > 0:
            parts.append(f"snow {om['snow_in']:.2f}in")
    elif precip_pct is not None:
        parts.append(f"precip {precip_pct}%")
    wx = ', '.join(parts) if parts else venue.get('fullName', '')

    severe_reasons = []
    if om is not None:
        if om['total_in'] >= 0.15 or om['peak_in_hr'] >= 0.10:
            severe_reasons.append(f"rain {om['total_in']:.2f}in (pk {om['peak_in_hr']:.2f}/hr)")
    elif precip_pct is not None and precip_pct >= 60:
        severe_reasons.append(f"precip {precip_pct}%")
    # 2021-2025 backtest: Overs held up at 20-24 mph gusts and collapsed at 25+; snow alone did not hurt Overs
    if gust is not None and gust >= 25:
        severe_reasons.append(f"gust {gust:.0f}mph")
    if any(k in cond_l for k in ('heavy rain', 'sleet', 'thunderstorm', 'freezing')):
        severe_reasons.append(cond)
    if severe_reasons:
        return wx, 'severe', ', '.join(severe_reasons)

    mod_reasons = []
    if om is not None:
        if om['total_in'] >= 0.05 or om['peak_in_hr'] >= 0.03:
            mod_reasons.append(f"rain {om['total_in']:.2f}in (pk {om['peak_in_hr']:.2f}/hr)")
    else:
        if precip_pct is not None and precip_pct >= 35:
            mod_reasons.append(f"precip {precip_pct}%")
        if any(k in cond_l for k in ('rain', 'shower', 'drizzle')):
            mod_reasons.append(cond)
    if gust is not None and gust >= 15:
        mod_reasons.append(f"gust {gust:.0f}mph")
    if mod_reasons:
        return wx, 'moderate', ', '.join(mod_reasons)

    return wx, 'clear', ''


def roster_status(team_id):
    """Current Out/Doubtful/IR from the team roster. The game summary sometimes omits a ruled-out QB."""
    out = []
    try:
        roster = get(f'https://site.api.espn.com/apis/site/v2/sports/football/nfl/teams/{team_id}/roster')
    except Exception:
        return out
    for grp in roster.get('athletes') or []:
        for ath in grp.get('items') or []:
            pos = (ath.get('position') or {}).get('abbreviation', '')
            name = ath.get('displayName', '')
            for inj in ath.get('injuries') or []:
                st = inj.get('status', '')
                if st in ('Out', 'Doubtful', 'Injured Reserve'):
                    out.append((pos, name, st))
    return out


def fetch_football_context(path, event_id, away_ab, home_ab, kickoff_iso='', away_id=None, home_id=None):
    try:
        s = get(f'https://site.api.espn.com/apis/site/v2/sports/{path}/summary?event={event_id}')
    except Exception:
        s = {}
    gi = s.get('gameInfo') or {}
    venue = gi.get('venue') or {}
    w = gi.get('weather') or {}
    om = None if venue.get('indoor') else fetch_open_meteo_window(venue, kickoff_iso)
    wx, wx_sev, wx_reason = classify_weather(venue, w, om)

    qb_kills = []
    inj_notes = []
    skill_outs = {'away': set(), 'home': set()}
    seen = set()

    def add_injury(tab, pos, name, st, side):
        key = (tab, pos, name, st)
        if key in seen:
            return
        seen.add(key)
        if pos == 'QB' and st in ('Out', 'Doubtful'):
            qb_kills.append((tab, name, st))
        if st in ('Out', 'Doubtful') and pos in KEY_POS:
            inj_notes.append(f"{tab} {pos} {name} {st}")
        if side and st in ('Out', 'Doubtful') and pos in ('RB', 'WR'):
            skill_outs[side].add(pos)

    for t in s.get('injuries') or []:
        tab = (t.get('team') or {}).get('abbreviation', '')
        side = 'away' if tab == away_ab else 'home' if tab == home_ab else None
        for i in t.get('injuries') or []:
            ath = i.get('athlete') or {}
            pos = (ath.get('position') or {}).get('abbreviation', '')
            add_injury(tab, pos, ath.get('displayName', ''), i.get('status', ''), side)
    if path.endswith('/nfl'):
        for side, tab, tid in (('away', away_ab, away_id), ('home', home_ab, home_id)):
            if not tid:
                continue
            for pos, name, st in roster_status(tid):
                add_injury(tab, pos, name, st, side)
    return wx, wx_sev, wx_reason, qb_kills, inj_notes, skill_outs


def base_units(oh, ah, is_anchor, gap=0.0, min_gap=1.0):
    ratio = (gap / min_gap) if min_gap else 0.0
    # Extreme extreme case: 6/6 dual with massive blend gap (>= 4x min gap)
    if oh == 6 and ah == 6 and ratio >= 4.0:
        return 4.0
    if oh == 6 and ah == 6 and ratio >= 3.0:
        return 3.5
    # Normal max play (3U): 6/6 dual or 5/6+ anchor with >= 2x min gap
    if (oh == 6 and ah == 6 and ratio >= 2.0) or (is_anchor and oh >= 5 and ah >= 5 and ratio >= 2.0):
        return 3.0
    if is_anchor or (oh >= 5 and ah >= 5):
        return 2.0
    if max(oh, ah) >= 5 and min(oh, ah) >= 4:
        return 1.5
    return 1.0


def run_scan(date_str):
    all_candidates = {'NFL': [], 'CBB': [], 'CFB': []}
    passed_notes = {'NFL': [], 'CBB': [], 'CFB': []}
    nfl_games = []

    for sport, (path, tt_gap, gt_gap, extra) in CFG.items():
        sb = get(f'https://site.api.espn.com/apis/site/v2/sports/{path}/scoreboard?dates={date_str}{extra}')
        games = []
        for ev in sb.get('events') or []:
            c = ev['competitions'][0]
            if c['status']['type'].get('state') != 'pre':
                continue
            od = (c.get('odds') or [None])[0] or {}
            if not od.get('overUnder') or od.get('spread') is None:
                continue
            tm = {x['homeAway']: x['team'] for x in c['competitors']}
            tot = float(od['overUnder'])
            sp = abs(float(od['spread']))
            hs = -sp if (od.get('homeTeamOdds') or {}).get('favorite') else sp
            games.append({
                'id': ev['id'],
                'h': tm['home'],
                'a': tm['away'],
                'tot': tot,
                'hs': hs,
                'sp': sp,
                't': ev['date'][11:16],
                'iso': ev['date'],
            })

        if sport == 'NFL':
            nfl_games = [g for g in games if nfl_game_allowed(date_str, g['sp'])]
        ids = {g['h']['id'] for g in games} | {g['a']['id'] for g in games}
        if sport == 'CFB':
            sb_logs = cfb_scoreboard_logs(path, date_str) if games else {}
            logs_map = {i: sb_logs.get(i, []) for i in ids}
        else:
            with ThreadPoolExecutor(12) as ex:
                logs_map = dict(zip(ids, ex.map(lambda i: fetch_logs(path, i, date_str), ids)))

        for g in games:
            h, a = g['h'], g['a']
            matchup = f"{a['abbreviation']} @ {h['abbreviation']}"
            ginfo = {
                'iso': g['iso'],
                'aname': a.get('displayName') or a['abbreviation'],
                'hname': h.get('displayName') or h['abbreviation'],
                'tot': g['tot'],
                'hs': g['hs'],
            }
            if g['sp'] > 20:
                passed_notes[sport].append(f"{matchup} (spread {g['sp']:.1f} > 20)")
                continue
            if sport == 'NFL' and not nfl_game_allowed(date_str, g['sp']):
                week = nfl_week(date_str)
                if week < NFL_MIN_WEEK:
                    passed_notes[sport].append(f"{matchup} (NFL week {week} < {NFL_MIN_WEEK})")
                else:
                    passed_notes[sport].append(f"{matchup} (spread {g['sp']:.1f} > {NFL_MAX_SPREAD:g})")
                continue
            hl, al = logs_map[h['id']], logs_map[a['id']]
            min_games = 6 if sport == 'CBB' else 4
            if len(hl) < min_games or len(al) < min_games:
                continue

            a_own, at = venue_slice(al, 'away')
            h_own, ht = venue_slice(hl, 'home')
            a_gf = [x['gf'] for x in a_own]
            a_ga = [x['ga'] for x in a_own]
            h_gf = [x['gf'] for x in h_own]
            h_ga = [x['ga'] for x in h_own]
            a_tt = (g['tot'] + g['hs']) / 2
            h_tt = (g['tot'] - g['hs']) / 2
            avg = lambda v: sum(v) / len(v)
            a_bl = (avg(a_gf) + avg(h_ga)) / 2
            h_bl = (avg(h_gf) + avg(a_ga)) / 2

            # Team totals
            min_hits_req = 5 if sport == 'CBB' else 4
            for team, tid, own, allow, tt, bl, tag in (
                (a['abbreviation'], a['id'], a_gf, h_ga, a_tt, a_bl, f'{at}/{ht}'),
                (h['abbreviation'], h['id'], h_gf, a_ga, h_tt, h_bl, f'{ht}/{at}'),
            ):
                for side in ('O', 'U'):
                    oh, ah = hits(own, tt, side), hits(allow, tt, side)
                    gap = (bl - tt) if side == 'O' else (tt - bl)
                    nh_o = max(min_hits_req, need_hits(own)) if len(own) >= 6 else need_hits(own)
                    nh_a = max(min_hits_req, need_hits(allow)) if len(allow) >= 6 else need_hits(allow)
                    if tt_gap is not None and oh >= nh_o and ah >= nh_a and gap >= tt_gap:
                        all_candidates[sport].append({
                            'sport': sport,
                            'path': path,
                            'event_id': g['id'],
                            'matchup': matchup,
                            'time': g['t'],
                            'hid': h['id'],
                            'aid': a['id'],
                            'hab': h['abbreviation'],
                            'aab': a['abbreviation'],
                            'market': 'TT',
                            'team': team,
                            'target_id': tid,
                            'side': side,
                            'line': tt,
                            'play': f"{team} TT {side}{tt:.1f}",
                            'oh': oh,
                            'no': len(own),
                            'ah': ah,
                            'na': len(allow),
                            'blend': bl,
                            'gap': gap,
                            'tag': tag,
                            'team_name': ginfo['aname'] if tid == a['id'] else ginfo['hname'],
                            'form_vals': list(own),
                            'allow_vals': list(allow),
                            'overall_vals': [x['gf'] for x in (al if tid == a['id'] else hl)[-6:]],
                            **ginfo,
                        })

            # Game totals
            a_gt = [x['gf'] + x['ga'] for x in al[-6:]]
            h_gt = [x['gf'] + x['ga'] for x in hl[-6:]]
            if len(a_gt) == 6 and len(h_gt) == 6:
                proj = a_bl + h_bl
                for side in ('O', 'U'):
                    if sport == 'NFL' and side == 'O':
                        continue
                    oh, ah = hits(a_gt, g['tot'], side), hits(h_gt, g['tot'], side)
                    gap = (proj - g['tot']) if side == 'O' else (g['tot'] - proj)
                    if oh >= min_hits_req and ah >= min_hits_req and gap >= gt_gap:
                        all_candidates[sport].append({
                            'sport': sport,
                            'path': path,
                            'event_id': g['id'],
                            'matchup': matchup,
                            'time': g['t'],
                            'hid': h['id'],
                            'aid': a['id'],
                            'hab': h['abbreviation'],
                            'aab': a['abbreviation'],
                            'market': 'GAME',
                            'team': 'GAME',
                            'target_id': 'GAME',
                            'side': side,
                            'line': g['tot'],
                            'play': f"{a['abbreviation']}/{h['abbreviation']} {side}{g['tot']:.1f}",
                            'oh': oh,
                            'no': 6,
                            'ah': ah,
                            'na': 6,
                            'blend': proj,
                            'gap': gap,
                            'tag': 'L6gt',
                            'team_name': 'Game total',
                            'form_vals': list(a_gt),
                            'allow_vals': list(h_gt),
                            **ginfo,
                        })

    # Rank by gap, enrich with H2H + NFL weather/injuries/QB kill, de-nest
    final_plays = {'NFL': [], 'CBB': [], 'CFB': []}
    killed = []

    fb_ctx_cache = {}
    for sport in ('NFL', 'CBB', 'CFB'):
        cands = sorted(all_candidates[sport], key=lambda x: -x['gap'])
        used_games = set()
        anchor_assigned = False

        for p in cands:
            if p['event_id'] in used_games:
                passed_notes[sport].append(f"{p['play']} (de-nested; stronger play in {p['matchup']})")
                continue

            # NFL & CFB weather, injuries, QB kill
            wx, wx_sev, wx_reason, inj_notes = '', 'clear', '', []
            if sport in ('NFL', 'CFB'):
                if p['event_id'] not in fb_ctx_cache:
                    fb_ctx_cache[p['event_id']] = fetch_football_context(
                        p['path'], p['event_id'], p['aab'], p['hab'], p.get('iso', ''), p.get('aid'), p.get('hid'))
                wx, wx_sev, wx_reason, qb_kills, inj_notes, skill_outs = fb_ctx_cache[p['event_id']]
                # Check QB hard kill
                kill_hit = None
                for qtab, qname, qst in qb_kills:
                    if p['market'] == 'TT' and p['team'] == qtab:
                        kill_hit = f"{qtab} QB {qname} {qst}"
                    elif p['market'] == 'GAME' and p['side'] == 'O':
                        kill_hit = f"{qtab} QB {qname} {qst}"
                if kill_hit:
                    killed.append(f"{p['sport']} {p['play']} ({p['matchup']}) — HARD KILL: {kill_hit}")
                    continue
                # NFL team-total unders: recent scoring has to agree, and an opponent QB or
                # skill-player absence can give this team extra possessions.
                if sport == 'NFL' and p['market'] == 'TT' and p['side'] == 'U':
                    overall = p.get('overall_vals') or []
                    if len(overall) == 6:
                        ohits = hits(overall, p['line'], 'U')
                        if ohits < 4:
                            killed.append(
                                f"{p['sport']} {p['play']} ({p['matchup']}) — HARD KILL: last 6 overall {ohits}/6 under "
                                f"({', '.join(f'{v:g}' for v in overall)})"
                            )
                            continue
                    opp = p['hab'] if p['team'] == p['aab'] else p['aab']
                    opp_side = 'home' if p['team'] == p['aab'] else 'away'
                    qb_hit = next((f"{qtab} QB {qname} {qst}" for qtab, qname, qst in qb_kills if qtab == opp), None)
                    if qb_hit:
                        killed.append(
                            f"{p['sport']} {p['play']} ({p['matchup']}) — HARD KILL: opponent {qb_hit}, possession risk"
                        )
                        continue
                    if skill_outs.get(opp_side, set()) >= {'RB', 'WR'}:
                        killed.append(
                            f"{p['sport']} {p['play']} ({p['matchup']}) — HARD KILL: opponent RB and WR out, possession risk"
                        )
                        continue
                # Severe weather hard kill on Overs (Unders unchanged)
                if p['side'] == 'O' and wx_sev == 'severe':
                    killed.append(f"{p['sport']} {p['play']} ({p['matchup']}) — HARD KILL: Weather ({wx_reason})")
                    continue

            # H2H
            m, agree, n = fetch_h2h(p['path'], p['hid'], p['aid'], p['target_id'], p['line'], p['side'])
            if sport == 'NFL' and n >= 2 and agree <= (0 if n == 2 else 1):
                killed.append(f"{p['sport']} {p['play']} ({p['matchup']}) — HARD KILL: H2H {agree}/{n} fight")
                continue
            _, tt_g, gt_g, _ = CFG[sport]
            mg = (tt_g if p['market'] == 'TT' else gt_g) or 1.0
            bu = base_units(p['oh'], p['ah'], is_anchor=(not anchor_assigned), gap=p['gap'], min_gap=mg)
            extreme = (p['oh'] == 6 and p['ah'] == 6 and p['gap'] >= 3.0 * mg)
            units, h2h_note = apply_h2h(bu, agree, n, extreme=extreme)
            if p['side'] == 'O' and wx_sev == 'moderate':
                units = max(0.5, units - 0.5)
                wx = f"{wx} (moderate wx → -0.5U)" if wx else f"moderate wx ({wx_reason}) → -0.5U"
            anchor_assigned = True
            used_games.add(p['event_id'])

            p.update({
                'base_u': bu,
                'units': units,
                'h2h_note': h2h_note,
                'wx': wx,
                'inj': inj_notes[:6],
            })
            final_plays[sport].append(p)

    # Cap to preferred slip sizes: top 4 CBB, top 4 NFL
    by_units = lambda x: (-x['units'], -x['gap'])
    slip_cbb = sorted(final_plays['CBB'][:4], key=by_units)
    slip_nfl = sorted(final_plays['NFL'][:4], key=by_units)
    slip_cfb = sorted(final_plays['CFB'][:4], key=by_units)

    q1_plays, q1_notes = scan_nfl_q1(date_str, nfl_games)
    slip_nfl += q1_plays
    passed_notes['NFL'] += q1_notes
    return slip_nfl, slip_cbb, slip_cfb, killed, passed_notes


def format_card(date_str, slip_nfl, slip_cbb, slip_cfb, killed, passed_notes):
    lines = [f"Form Allow Daily Card — {date_str[:4]}-{date_str[4:6]}-{date_str[6:]}",
             "Venue-split L6 duals + blend gap + H2H sizing + weather/injuries/QB kill",
             "NFL: spread 3 or less, week 10 or later",
             "=" * 68]

    for sport, plays in (('NFL', slip_nfl), ('CBB', slip_cbb), ('CFB', slip_cfb)):
        lines.append(f"\n[{sport}]")
        if not plays:
            lines.append("  No qualifying plays.")
            continue
        for i, p in enumerate(plays, 1):
            lines.append(
                f"  {i}. {p['units']:.1f}U {p['play']} ({p['matchup']}, {p['time']}Z) "
                f"— {p['oh']}/{p['no']} + {p['ah']}/{p['na']} · blend {p['blend']:.1f} (gap {p['gap']:+.1f}) · {p['h2h_note']}"
            )
            if p['wx']:
                lines.append(f"     WX: {p['wx']}")
            if p['inj']:
                lines.append(f"     INJ: {'; '.join(p['inj'])}")

    total_u = sum(p['units'] for p in slip_nfl + slip_cbb + slip_cfb)
    lines.append(f"\nTotal exposure: {total_u:.1f}U")
    if slip_cbb:
        cbb_u = sum(p['units'] for p in slip_cbb[:3])
        lines.append(f"CBB-only tighter slip: top {min(3, len(slip_cbb))} ({cbb_u:.1f}U)")

    if killed:
        lines.append("\n[HARD KILLS]")
        for k in killed:
            lines.append(f"  - {k}")

    passes = passed_notes['NFL'] + passed_notes['CBB'] + passed_notes['CFB']
    if passes:
        lines.append("\n[PASSED]")
        for note in passes[:10]:
            lines.append(f"  - {note}")

    return '\n'.join(lines)


if __name__ == '__main__':
    date_str = sys.argv[1] if len(sys.argv) > 1 and not sys.argv[1].startswith('--') else datetime.datetime.utcnow().strftime('%Y%m%d')
    slip_nfl, slip_cbb, slip_cfb, killed, passed_notes = run_scan(date_str)
    print(format_card(date_str, slip_nfl, slip_cbb, slip_cfb, killed, passed_notes))
