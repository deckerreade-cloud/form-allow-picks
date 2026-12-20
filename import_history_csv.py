"""Import graded pick history from a tracker CSV export into brand/grade-ledger.csv.

Usage:
    python3 import_history_csv.py "/Users/readed./Downloads/history 3.csv"
"""
import csv
import datetime
import os
import sys
from zoneinfo import ZoneInfo

HERE = os.path.dirname(os.path.abspath(__file__))
LEDGER_CSV = os.path.join(HERE, 'brand', 'grade-ledger.csv')
ET = ZoneInfo('America/New_York')

LEAGUE_MAP = {
    'nfl': 'NFL',
    'ncaab': 'CBB',
    'ncaaf': 'CFB',
    'champions': 'SOCCER',
    'epl': 'SOCCER',
    'europa': 'SOCCER',
    'laliga': 'SOCCER',
    'seriea': 'SOCCER',
    'bundesliga': 'SOCCER',
    'ligue1': 'SOCCER',
}
RES_MAP = {'win': 'W', 'loss': 'L', 'push': 'P'}
FIELDS = ['date', 'sport', 'matchup', 'play', 'market', 'units', 'odds', 'result', 'pnl_units', 'h2h_note', 'notes']


def to_et_date(iso_str):
    dt = datetime.datetime.fromisoformat(iso_str.replace('Z', '+00:00'))
    return dt.astimezone(ET).strftime('%Y-%m-%d')


def parse_history_csv(path):
    with open(path, newline='') as f:
        lines = [ln for ln in f]
    if lines and lines[0].startswith('data:text/csv'):
        lines = lines[1:]

    # Split straight bets from the Parlays/Teasers section at the bottom
    parlay_idx = next((i for i, ln in enumerate(lines) if 'Parlays/Teasers' in ln), len(lines))
    straight_lines = [ln for ln in lines[:parlay_idx] if ln.strip()]
    parlay_lines = [ln for ln in lines[parlay_idx + 1:] if ln.strip()]

    imported = []

    # 1. Straight bets
    for r in csv.DictReader(straight_lines):
        res = RES_MAP.get((r.get('Result') or '').strip().lower())
        if not res:
            continue
        league = (r.get('League') or '').strip().lower()
        sport = LEAGUE_MAP.get(league, league.upper() or 'OTHER')
        date = to_et_date(r['Start Time'].strip())
        matchup = (r.get('Game') or '').strip()
        desc = (r.get('Pick Desc') or '').strip()
        bet_type = (r.get('Type') or '').strip()
        period = (r.get('Period') or '').strip()
        odds = (r.get('Odds') or '').strip()
        line = (r.get('Odds/Spread/Total') or '').strip()
        if not desc:
            desc = f"{matchup} {bet_type} {line} ({odds})".strip()
        market = f"{period}_{bet_type}".upper() if period and period != 'game' else bet_type.upper()
        imported.append({
            'date': date,
            'sport': sport,
            'matchup': matchup,
            'play': desc,
            'market': market,
            'units': (r.get('Units Wagered') or '1').strip(),
            'odds': odds,
            'result': res,
            'pnl_units': (r.get('Units Net') or '0').strip(),
            'h2h_note': '',
            'notes': 'imported; live' if '(Live)' in desc else 'imported',
        })

    # 2. Parlays/Teasers section
    if parlay_lines:
        rows = list(csv.reader(parlay_lines))
        # rows[0] is header: Pick Desc,Type,Odds,Result,Units Wagered,Units Net,...
        i = 1
        while i < len(rows):
            row = rows[i]
            if row and row[0].strip():
                desc, btype, odds, res_raw, uw, un = (row + [''] * 6)[:6]
                res = RES_MAP.get(res_raw.strip().lower())
                # Collect leg sub-rows (start with blank col 0)
                legs = []
                date = ''
                j = i + 1
                while j < len(rows) and rows[j] and not rows[j][0].strip():
                    leg = rows[j]
                    if len(leg) >= 5:
                        if not date and leg[2].strip():
                            date = to_et_date(leg[2].strip())
                        legs.append(leg[4].strip() or leg[3].strip())
                    j += 1
                if res and date:
                    imported.append({
                        'date': date,
                        'sport': 'PARLAY',
                        'matchup': ' / '.join(legs),
                        'play': f"{desc.strip()}: {' + '.join(legs)}" if legs else desc.strip(),
                        'market': btype.strip().upper() or 'PARLAY',
                        'units': uw.strip(),
                        'odds': odds.strip(),
                        'result': res,
                        'pnl_units': un.strip(),
                        'h2h_note': '',
                        'notes': 'imported',
                    })
                i = j
            else:
                i += 1

    return imported


def main():
    src = sys.argv[1] if len(sys.argv) > 1 else '/Users/readed./Downloads/history 3.csv'
    imported = parse_history_csv(src)

    # Preserve existing ungraded (pending) rows from brand/grade-ledger.csv
    pending = []
    if os.path.exists(LEDGER_CSV):
        with open(LEDGER_CSV, newline='') as f:
            for r in csv.DictReader(f):
                if (r.get('result') or '').strip().upper() not in ('W', 'L', 'P'):
                    pending.append({k: r.get(k, '') for k in FIELDS})

    all_rows = sorted(imported, key=lambda x: x['date']) + pending
    with open(LEDGER_CSV, 'w', newline='') as f:
        w = csv.DictWriter(f, fieldnames=FIELDS)
        w.writeheader()
        w.writerows(all_rows)

    wins = sum(1 for r in imported if r['result'] == 'W')
    losses = sum(1 for r in imported if r['result'] == 'L')
    pushes = sum(1 for r in imported if r['result'] == 'P')
    pnl = sum(float(r['pnl_units']) for r in imported)
    print(f"Imported {len(imported)} graded plays ({wins}-{losses}-{pushes}, {pnl:+.2f}U) + kept {len(pending)} pending rows")


if __name__ == '__main__':
    main()
