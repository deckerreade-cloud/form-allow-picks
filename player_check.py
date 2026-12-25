"""Check one player's prop against the same rules scan_props.py uses (manual lookup, prints only).

Usage: ODDS_API_KEY=... python3 player_check.py YYYYMMDD "Player Name" "Receptions"
"""
import os
import sys
import datetime

import scan_props as sp


def main():
    date_str, name, label = sys.argv[1], sys.argv[2], sys.argv[3]
    key = (os.environ.get('ODDS_API_KEY') or '').strip()
    if not key:
        print('missing ODDS_API_KEY')
        return
    cfg = sp.SPORTS['NFL']
    iso = f"{date_str[:4]}-{date_str[4:6]}-{date_str[6:]}"
    season = int(date_str[:4]) if int(date_str[4:6]) >= 8 else int(date_str[:4]) - 1

    games = sp.fetch_espn_games(cfg, date_str)
    team_ids = {str(g['h']['id']) for g in games} | {str(g['a']['id']) for g in games}
    roster = {}
    for t in team_ids:
        roster.update(sp.fetch_roster_map(cfg, t))
    ath = roster.get(sp.norm_name(name))
    if not ath:
        print(f'{name} not found on tonight\'s rosters')
        return
    game = next(g for g in games if str(g['h']['id']) == ath['team_id'] or str(g['a']['id']) == ath['team_id'])
    opp_id = str(game['a']['id']) if str(game['h']['id']) == ath['team_id'] else str(game['h']['id'])

    raw = sp.fetch_odds_api_props('NFL', cfg, key, iso)
    market_key = next((k for k, v in sp.ALL_MARKETS.items() if v[0] == label), None)
    lines = [r for r in raw if sp.norm_name(r['player']) == sp.norm_name(name) and r['market_key'] == market_key]
    print(f"{ath['name']} ({ath['pos']}) vs {opp_id} — {game['a']['displayName']} @ {game['h']['displayName']}")
    if not lines:
        print(f'No {label} line posted for {name}')
        last = sp.norm_name(name.split()[-1])
        near = [(r['player'], r['market_key'], r['line']) for r in raw if last in sp.norm_name(r['player'])]
        print(f'Any props with "{name.split()[-1]}" in name: {near}')
        return
    for r in lines:
        print(f"Line: {label} {r['line']}  book(first): {r['book']}  prices: {r.get('prices')}")

    stat_name, min_gap, def_metric = sp.ALL_MARKETS[market_key][2], sp.ALL_MARKETS[market_key][1], sp.ALL_MARKETS[market_key][3]
    rows = sp.fetch_player_games(cfg, ath['id'], stat_name)
    own = [v for _, _, v in rows[:6]]
    print(f"L6 {label}: {own}")

    defense, _ = sp.build_defense_table(cfg, season)
    pos_grp = sp.norm_pos(ath['pos'])
    dd = defense.get(opp_id) or {}
    rank, allowed, lg = (dd.get((def_metric, pos_grp)) or dd.get((def_metric, 'ALL')) or (None, 0, 0))
    n_teams = len(defense)
    print(f"Opponent rank vs {pos_grp} {label}: {rank}/{n_teams} (allows {allowed:.1f}, league {lg:.1f})")

    for r in lines:
        line = r['line']
        for side in ('O', 'U'):
            oh = sum(1 for v in own if (v > line if side == 'O' else v < line))
            proj = (sum(own) / len(own)) * (max(0.75, min(1.25, allowed / lg)) if lg > 0 else 1.0)
            gap = (proj - line) if side == 'O' else (line - proj)
            allow_ok = (rank > n_teams / 2) if side == 'O' else (rank <= n_teams / 2)
            need = 4 if len(own) >= 6 else 3
            over_ok = side == 'U' or (label in cfg['over_markets'] and oh >= sp.OVER_MIN_FORM)
            price = (r.get('prices') or {}).get(side)
            print(f"{side} {line}: hits {oh}/{len(own)} | proj {proj:.1f} gap {gap:+.1f} (min {min_gap}) | "
                  f"defense ok {allow_ok} | form ok {oh >= need} | over-rule ok {over_ok} | price {price}")


if __name__ == '__main__':
    main()
