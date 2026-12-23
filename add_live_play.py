"""Append a live play to data/live-plays.json and brand/grade-ledger.csv.

Used by .github/workflows/live-play.yml (or run locally).
"""
import csv
import datetime
import json
import os
from zoneinfo import ZoneInfo

HERE = os.path.dirname(os.path.abspath(__file__))
LIVE_JSON = os.path.join(HERE, 'data', 'live-plays.json')
LEDGER_CSV = os.path.join(HERE, 'brand', 'grade-ledger.csv')
FIELDS = ['date', 'sport', 'matchup', 'play', 'market', 'units', 'odds', 'result', 'pnl_units', 'h2h_note', 'notes']


def main():
    now = datetime.datetime.now(ZoneInfo('America/New_York'))
    date_iso = now.strftime('%Y-%m-%d')
    time_et = now.astimezone(ZoneInfo('America/Los_Angeles')).strftime('%-I:%M %p %Z')

    sport = (os.environ.get('LIVE_SPORT') or 'NFL').strip().upper()
    play = (os.environ.get('LIVE_PLAY') or '').strip()
    matchup = (os.environ.get('LIVE_MATCHUP') or '').strip()
    odds = (os.environ.get('LIVE_ODDS') or '-110').strip()
    note = (os.environ.get('LIVE_NOTE') or '').strip()
    try:
        units = float((os.environ.get('LIVE_UNITS') or '1.0').strip())
    except ValueError:
        units = 1.0

    if not play:
        raise SystemExit('LIVE_PLAY is required')

    plays = []
    if os.path.exists(LIVE_JSON):
        with open(LIVE_JSON) as f:
            plays = json.load(f)

    entry = {
        'date': date_iso,
        'time_et': time_et,
        'sport': sport,
        'matchup': matchup,
        'play': play,
        'units': units,
        'odds': odds,
        'note': note,
    }
    plays.append(entry)
    os.makedirs(os.path.dirname(LIVE_JSON), exist_ok=True)
    with open(LIVE_JSON, 'w') as f:
        json.dump(plays, f, indent=2)

    file_exists = os.path.exists(LEDGER_CSV)
    with open(LEDGER_CSV, 'a', newline='') as f:
        w = csv.DictWriter(f, fieldnames=FIELDS)
        if not file_exists:
            w.writeheader()
        w.writerow({
            'date': date_iso,
            'sport': sport,
            'matchup': matchup,
            'play': f"(Live) {play}",
            'market': 'LIVE',
            'units': f"{units:g}",
            'odds': odds,
            'result': '',
            'pnl_units': '',
            'h2h_note': '',
            'notes': note or 'live',
        })
    print(f"Added live play: [{sport}] {play} ({units:g}U @ {odds})")


if __name__ == '__main__':
    main()
