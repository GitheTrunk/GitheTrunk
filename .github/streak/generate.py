"""Draw total contributions, current streak and longest streak as an SVG card.

Usage:  GITHUB_TOKEN=... PROFILE_USER=... python3 generate.py <output-dir>
Writes: streak-dark.svg and streak-light.svg. Needs only the standard library.
"""

import datetime
import json
import os
import sys
import urllib.request

THEMES = {
    "dark": {"accent": "#58a6ff", "text": "#ffffff"},
    "light": {"accent": "#0969da", "text": "#24292f"},
}
CALENDAR = "contributionCalendar{weeks{contributionDays{date contributionCount}}}"
FLAME = "M1 0C2 5-7 8-7 15A7 7 0 0 0 7 15C7 11 5 8 4 6C4 8 3 9 2 9C3 6 3 3 1 0ZM0 19A3 3 0 0 1-3 16C-3 13 0 13 0 10C2 12 3 14 3 16A3 3 0 0 1 0 19Z"


def query(token, text, login):
    request = urllib.request.Request(
        "https://api.github.com/graphql",
        data=json.dumps({"query": text, "variables": {"login": login}}).encode(),
        headers={"Authorization": f"Bearer {token}", "User-Agent": "streak-card"},
    )
    with urllib.request.urlopen(request, timeout=30) as response:
        payload = json.load(response)
    if payload.get("errors") or not (payload.get("data") or {}).get("user"):
        sys.exit(f"GitHub API error: {payload.get('errors') or 'user not found'}")
    return payload["data"]["user"]


def read_days(collection):
    return {datetime.date.fromisoformat(day["date"]): day["contributionCount"]
            for week in collection["contributionCalendar"]["weeks"]
            for day in week["contributionDays"]}


def fetch_days(login, token):
    """Return {date: count} for every year on GitHub, up to today."""
    recent = query(token, "query($login:String!){user(login:$login){contributionsCollection{"
                          f"contributionYears {CALENDAR}}}}}}}", login)["contributionsCollection"]
    days = read_days(recent)
    today = max(days)  # GitHub's idea of today, which can differ from the runner's
    years = " ".join(
        f'y{year}:contributionsCollection(from:"{year}-01-01T00:00:00Z",to:"{year}-12-31T23:59:59Z"){{{CALENDAR}}}'
        for year in recent["contributionYears"])
    if years:
        for collection in query(token, f"query($login:String!){{user(login:$login){{{years}}}}}", login).values():
            for date, count in read_days(collection).items():
                days[date] = max(count, days.get(date, 0))
    return {date: count for date, count in days.items() if date <= today}


def summarise(days):
    """Return total, first active day, and (length, start, end) of both streaks."""
    today, one = max(days), datetime.timedelta(days=1)
    runs = []
    for date in sorted(date for date, count in days.items() if count):
        if runs and date - runs[-1][1] == one:
            runs[-1][1] = date
        else:
            runs.append([date, date])
    streaks = [((end - start).days + 1, start, end) for start, end in runs]
    # A day without contributions only ends the streak once that day is over.
    alive = streaks and streaks[-1][2] >= today - one
    return {
        "total": sum(days.values()),
        "first": runs[0][0] if runs else None,
        "current": streaks[-1] if alive else (0, today, today),
        "longest": max(streaks, key=lambda streak: streak[0], default=(0, today, today)),
        "today": today,
    }


def label(start, end, today):
    def show(date):
        return f"{date:%b} {date.day}" + ("" if date.year == today.year else f", {date.year}")
    return show(start) if start == end else f"{show(start)} - {show(end)}"


def render(theme, stats):
    accent, ink = THEMES[theme]["accent"], THEMES[theme]["text"]
    today, first = stats["today"], stats["first"]
    current, longest = stats["current"], stats["longest"]
    since = f"{first:%b} {first.day}, {first.year} - Present" if first else "No contributions yet"

    def column(x, number, title, dates, drop=0, weight=400):
        return (f'<text x="{x}" y="80" class="n">{number:,}</text>'
                f'<text x="{x}" y="{116 + drop}" class="t" font-weight="{weight}">{title}</text>'
                f'<text x="{x}" y="{146 + drop}" class="d">{dates}</text>')

    return (
        f'<svg xmlns="http://www.w3.org/2000/svg" width="495" height="195" viewBox="0 0 495 195" role="img">'
        f'<title>{stats["total"]:,} total contributions, current streak {current[0]} days, '
        f'longest streak {longest[0]} days</title>'
        f'<style>text{{font-family:"Segoe UI",Ubuntu,Helvetica,Arial,sans-serif;text-anchor:middle}}'
        f'.n{{font-size:28px;font-weight:700;fill:{ink}}}.t{{font-size:14px;fill:{ink}}}'
        f'.d{{font-size:12px;fill:{accent}}}'
        f'@keyframes in{{from{{opacity:0}}}}g{{animation:in .6s ease-out}}'
        f'@media(prefers-reduced-motion:reduce){{g{{animation:none}}}}</style>'
        f'<path d="M165 28V170M330 28V170" stroke="{accent}"/>'
        f'<g>{column(82.5, stats["total"], "Total Contributions", since)}</g>'
        # The ring is an arc with a gap at the top for the flame.
        f'<g><path d="M261.2 33.4A40 40 0 1 1 233.8 33.4" fill="none" stroke="{accent}" stroke-width="5"/>'
        f'<path d="{FLAME}" transform="translate(247.5 19.5)" fill="{accent}" fill-rule="evenodd"/>'
        f'{column(247.5, current[0], "Current Streak", label(*current[1:], today), 24, 700)}</g>'
        f'<g>{column(412.5, longest[0], "Longest Streak", label(*longest[1:], today))}</g></svg>\n')


def main():
    if len(sys.argv) != 2:
        sys.exit(__doc__)
    stats = summarise(fetch_days(os.environ["PROFILE_USER"], os.environ["GITHUB_TOKEN"]))
    os.makedirs(sys.argv[1], exist_ok=True)
    for theme in THEMES:
        with open(os.path.join(sys.argv[1], f"streak-{theme}.svg"), "w", encoding="utf-8") as out:
            out.write(render(theme, stats))
    print(f"{stats['total']} contributions, current streak {stats['current'][0]}, longest {stats['longest'][0]}")


if __name__ == "__main__":
    main()
