"""Draw GitHub totals and most used languages as two SVG cards.

Usage:  GITHUB_TOKEN=... PROFILE_USER=... python3 generate.py <output-dir>
Writes: stats-{dark,light}.svg and languages-{dark,light}.svg. Needs only the
standard library. Only public activity is counted, whatever the token can see.
"""

import html
import json
import math
import os
import sys
import urllib.parse
import urllib.request

THEMES = {
    "dark": {"accent": "#58a6ff", "text": "#ffffff", "track": "#58a6ff33"},
    "light": {"accent": "#0969da", "text": "#24292f", "track": "#0969da33"},
}
LANGUAGE_COUNT = 8
NO_COLOR = "#8b949e"  # for languages GitHub has no colour for

# Octicons, drawn on a 16x16 grid.
ICONS = {
    "star": "M8 .25a.75.75 0 01.673.418l1.882 3.815 4.21.612a.75.75 0 01.416 1.279l-3.046 2.97.719 4.192a.75.75 0 01-1.088.791L8 12.347l-3.766 1.98a.75.75 0 01-1.088-.79l.72-4.194L.818 6.374a.75.75 0 01.416-1.28l4.21-.611L7.327.668A.75.75 0 018 .25z",
    "commit": "M10.5 7.75a2.5 2.5 0 11-5 0 2.5 2.5 0 015 0zm1.43.75a4.002 4.002 0 01-7.86 0H.75a.75.75 0 110-1.5h3.32a4.001 4.001 0 017.86 0h3.32a.75.75 0 110 1.5h-3.32z",
    "pull": "M7.177 3.073L9.573.677A.25.25 0 0110 .854v4.792a.25.25 0 01-.427.177L7.177 3.427a.25.25 0 010-.354zM3.75 2.5a.75.75 0 100 1.5.75.75 0 000-1.5zm-2.25.75a2.25 2.25 0 113 2.122v5.256a2.251 2.251 0 11-1.5 0V5.372A2.25 2.25 0 011.5 3.25zM11 2.5h-1V4h1a1 1 0 011 1v5.628a2.251 2.251 0 101.5 0V5A2.5 2.5 0 0011 2.5zm1 10.25a.75.75 0 111.5 0 .75.75 0 01-1.5 0zM3.75 12a.75.75 0 100 1.5.75.75 0 000-1.5z",
    "issue": "M8 9.5a1.5 1.5 0 100-3 1.5 1.5 0 000 3zM8 0a8 8 0 100 16A8 8 0 008 0zM1.5 8a6.5 6.5 0 1113 0 6.5 6.5 0 01-13 0z",
    "repo": "M2 2.5A2.5 2.5 0 014.5 0h8.75a.75.75 0 01.75.75v12.5a.75.75 0 01-.75.75h-2.5a.75.75 0 110-1.5h1.75v-2h-8a1 1 0 00-.714 1.7.75.75 0 01-1.072 1.05A2.495 2.495 0 012 11.5v-9zm10.5-1V9h-8c-.356 0-.694.074-1 .208V2.5a1 1 0 011-1h8zM5 12.25v3.25a.25.25 0 00.4.2l1.45-1.087a.25.25 0 01.3 0L8.6 15.7a.25.25 0 00.4-.2v-3.25a.25.25 0 00-.25-.25h-3.5a.25.25 0 00-.25.25z",
    "github": "M8 0C3.58 0 0 3.58 0 8c0 3.54 2.29 6.53 5.47 7.59.4.07.55-.17.55-.38 0-.19-.01-.82-.01-1.49-2.01.37-2.53-.49-2.69-.94-.09-.23-.48-.94-.82-1.13-.28-.15-.68-.52-.01-.53.63-.01 1.08.58 1.23.82.72 1.21 1.87.87 2.33.66.07-.52.28-.87.51-1.07-1.78-.2-3.64-.89-3.64-3.95 0-.87.31-1.59.82-2.15-.08-.2-.36-1.02.08-2.12 0 0 .67-.21 2.2.82.64-.18 1.32-.27 2-.27.68 0 1.36.09 2 .27 1.53-1.04 2.2-.82 2.2-.82.44 1.1.16 1.92.08 2.12.51.56.82 1.27.82 2.15 0 3.07-1.87 3.75-3.65 3.95.29.25.54.73.54 1.48 0 1.07-.01 1.93-.01 2.2 0 .21.15.46.55.38A8.013 8.013 0 0016 8c0-4.42-3.58-8-8-8z",
}

TOTALS = """query($login:String!,$pulls:String!,$issues:String!,$reviews:String!){
  user(login:$login){
    name
    followers{totalCount}
    repositoriesContributedTo(privacy:PUBLIC,contributionTypes:[COMMIT,ISSUE,PULL_REQUEST,REPOSITORY]){totalCount}
  }
  pulls:search(query:$pulls,type:ISSUE){issueCount}
  issues:search(query:$issues,type:ISSUE){issueCount}
  reviews:search(query:$reviews,type:ISSUE){issueCount}
}"""
REPOSITORIES = """query($login:String!,$after:String){
  user(login:$login){
    repositories(first:100,after:$after,ownerAffiliations:OWNER,isFork:false,privacy:PUBLIC){
      pageInfo{hasNextPage endCursor}
      nodes{
        stargazerCount
        languages(first:100,orderBy:{field:SIZE,direction:DESC}){edges{size node{name color}}}
      }
    }
  }
}"""


def call(token, path, body=None):
    request = urllib.request.Request(
        f"https://api.github.com/{path}",
        data=json.dumps(body).encode() if body else None,
        headers={"Authorization": f"Bearer {token}", "User-Agent": "stats-card"},
    )
    with urllib.request.urlopen(request, timeout=30) as response:
        return json.load(response)


def query(token, text, **variables):
    payload = call(token, "graphql", {"query": text, "variables": variables})
    if payload.get("errors") or not (payload.get("data") or {}).get("user"):
        sys.exit(f"GitHub API error: {payload.get('errors') or 'user not found'}")
    return payload["data"]


def fetch_repositories(login, token):
    """Return every public repository the user owns, forks left out."""
    repositories, after = [], None
    while True:
        page = query(token, REPOSITORIES, login=login, after=after)["user"]["repositories"]
        repositories += page["nodes"]
        if not page["pageInfo"]["hasNextPage"]:
            return repositories
        after = page["pageInfo"]["endCursor"]


def fetch_stats(login, token, repositories):
    totals = query(token, TOTALS, login=login,
                   pulls=f"author:{login} is:pr is:public",
                   issues=f"author:{login} is:issue is:public",
                   reviews=f"reviewed-by:{login} -author:{login} is:pr is:public")
    # Only the REST API can count commits across all years.
    commits = call(token, "search/commits?per_page=1&q="
                   + urllib.parse.quote(f"author:{login} is:public"))
    return {
        "name": totals["user"]["name"] or login,
        "stars": sum(repository["stargazerCount"] for repository in repositories),
        "commits": commits["total_count"],
        "pulls": totals["pulls"]["issueCount"],
        "issues": totals["issues"]["issueCount"],
        "reviews": totals["reviews"]["issueCount"],
        "contributed": totals["user"]["repositoriesContributedTo"]["totalCount"],
        "followers": totals["user"]["followers"]["totalCount"],
    }


def score(stats):
    """Return 0-1 for the ring, using the github-readme-stats rank formula."""
    def exponential(value):
        return 1 - 2 ** -value

    def log_normal(value):
        return value / (1 + value)

    parts = [  # (weight, curve, value, median user)
        (2, exponential, stats["commits"], 1000),
        (3, exponential, stats["pulls"], 50),
        (1, exponential, stats["issues"], 25),
        (1, exponential, stats["reviews"], 2),
        (4, log_normal, stats["stars"], 50),
        (1, log_normal, stats["followers"], 10),
    ]
    return (sum(weight * curve(value / median) for weight, curve, value, median in parts)
            / sum(weight for weight, *_ in parts))


def rank_languages(repositories):
    """Return [(name, colour, share)] for the largest languages, shares adding up to 1."""
    sizes, colors = {}, {}
    for repository in repositories:
        for edge in repository["languages"]["edges"]:
            name = edge["node"]["name"]
            sizes[name] = sizes.get(name, 0) + edge["size"]
            colors[name] = edge["node"]["color"] or NO_COLOR
    top = sorted(sizes.items(), key=lambda item: (-item[1], item[0]))[:LANGUAGE_COUNT]
    total = sum(size for _, size in top)
    return [(name, colors[name], size / total) for name, size in top if size]


def card(theme, height, title, description, body):
    accent, ink = THEMES[theme]["accent"], THEMES[theme]["text"]
    return (
        f'<svg xmlns="http://www.w3.org/2000/svg" width="495" height="{height}" viewBox="0 0 495 {height}" role="img">'
        f'<title>{html.escape(description)}</title>'
        f'<style>text{{font-family:"Segoe UI",Ubuntu,Helvetica,Arial,sans-serif;font-size:14px;fill:{ink}}}'
        f'.h{{font-size:18px;font-weight:700;fill:{accent}}}.n{{font-weight:700;text-anchor:end}}'
        f'.l{{font-size:13px}}'
        f'@keyframes in{{from{{opacity:0}}}}g{{animation:in .6s ease-out}}'
        f'@media(prefers-reduced-motion:reduce){{g{{animation:none}}}}</style>'
        f'<text x="25" y="35" class="h">{html.escape(title)}</text>{body}</svg>\n')


def render_stats(theme, stats):
    accent, track = THEMES[theme]["accent"], THEMES[theme]["track"]
    rows = [
        ("star", "Total Stars Earned", stats["stars"]),
        ("commit", "Total Commits", stats["commits"]),
        ("pull", "Total PRs", stats["pulls"]),
        ("issue", "Total Issues", stats["issues"]),
        ("repo", "Contributed to (last year)", stats["contributed"]),
    ]
    lines = "".join(
        f'<path d="{ICONS[icon]}" transform="translate(25 {y - 12})" fill="{accent}" fill-rule="evenodd"/>'
        f'<text x="51" y="{y}">{label}</text><text x="310" y="{y}" class="n">{value:,}</text>'
        for y, (icon, label, value) in zip(range(68, 195, 26), rows))
    around = 2 * math.pi * 40
    ring = (
        f'<circle cx="405" cy="108" r="40" fill="none" stroke="{track}" stroke-width="6"/>'
        f'<circle cx="405" cy="108" r="40" fill="none" stroke="{accent}" stroke-width="6" stroke-linecap="round" '
        f'stroke-dasharray="{around * score(stats):.1f} {around:.1f}" transform="rotate(-90 405 108)"/>'
        f'<path d="{ICONS["github"]}" transform="translate(385 88) scale(2.5)" fill="{accent}"/>')
    description = ", ".join(f"{label}: {value:,}" for _, label, value in rows)
    return card(theme, 195, f"{stats['name']}'s GitHub Stats", description, f"<g>{lines}</g><g>{ring}</g>")


def render_languages(theme, languages):
    if not languages:
        return card(theme, 85, "Most Used Languages", "No languages yet",
                    '<text x="25" y="63">No languages yet</text>')
    bar, x = "", 25.0
    for _, color, share in languages:
        bar += f'<rect x="{x:.2f}" y="52" width="{445 * share:.2f}" height="8" fill="{color}"/>'
        x += 445 * share
    half = math.ceil(len(languages) / 2)  # two columns, read downwards
    legend = ""
    for index, (name, color, share) in enumerate(languages):
        left, y = 25 + 235 * (index // half), 87 + 25 * (index % half)
        legend += (f'<circle cx="{left + 5}" cy="{y - 4.5}" r="5" fill="{color}"/>'
                   f'<text x="{left + 18}" y="{y}" class="l">{html.escape(name)} {share:.1%}</text>')
    description = "Most used languages: " + ", ".join(f"{name} {share:.1%}" for name, _, share in languages)
    return card(theme, 80 + 25 * half, "Most Used Languages", description,
                '<clipPath id="bar"><rect x="25" y="52" width="445" height="8" rx="4"/></clipPath>'
                f'<g clip-path="url(#bar)">{bar}</g><g>{legend}</g>')


def main():
    if len(sys.argv) != 2:
        sys.exit(__doc__)
    login, token = os.environ["PROFILE_USER"], os.environ["GITHUB_TOKEN"]
    repositories = fetch_repositories(login, token)
    stats, languages = fetch_stats(login, token, repositories), rank_languages(repositories)
    os.makedirs(sys.argv[1], exist_ok=True)
    for theme in THEMES:
        for name, svg in (("stats", render_stats(theme, stats)), ("languages", render_languages(theme, languages))):
            with open(os.path.join(sys.argv[1], f"{name}-{theme}.svg"), "w", encoding="utf-8") as out:
                out.write(svg)
    print(stats)
    print(", ".join(f"{name} {share:.1%}" for name, _, share in languages))


if __name__ == "__main__":
    main()
