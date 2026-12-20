"""Draw a GitHub contribution calendar as an animated maze chase.

A small robot collects every contribution while four bugs hunt it. If a bug
gets too close, the robot "fixes" it and the bug restarts from a corner.

Usage:  GITHUB_TOKEN=... PROFILE_USER=... python3 generate.py <output-dir>
Writes: maze-dark.svg and maze-light.svg. Needs only the standard library.
"""

import datetime
import json
import os
import random
import sys
import urllib.request
from collections import deque

PITCH, SIZE = 16, 13          # distance between cells, and cell size
LEFT, TOP = 12, 28            # margins; TOP leaves room for month labels
TICK = 0.14                   # seconds the robot needs to cross one cell
WALL_CHANCE = 0.34            # share of the removable walls that are kept
PATIENCE = 25                 # ticks without a pickup before ignoring bugs
BUG_REST = 12                 # ticks a fixed bug stays away
TAIL = 14                     # ticks to pause and refill before looping

THEMES = {
    "dark": {
        "levels": ["#161b22", "#0d2a4d", "#1a4b8c", "#2f74d0", "#58a6ff"],
        "wall": "#8b949e", "text": "#8b949e",
        "body": "#e6edf3", "face": "#0d1117", "eye": "#58a6ff",
        "bugs": ["#ff7b72", "#d2a8ff", "#7ee787", "#ffa657"], "ink": "#0d1117",
    },
    "light": {
        "levels": ["#ebedf0", "#b6d7ff", "#79b8ff", "#388bfd", "#0969da"],
        "wall": "#6e7781", "text": "#57606a",
        "body": "#24292f", "face": "#ffffff", "eye": "#0969da",
        "bugs": ["#cf222e", "#8250df", "#1a7f37", "#bc4c00"], "ink": "#ffffff",
    },
}
LEVELS = ["NONE", "FIRST_QUARTILE", "SECOND_QUARTILE", "THIRD_QUARTILE", "FOURTH_QUARTILE"]
QUERY = """query($login:String!){user(login:$login){contributionsCollection{
contributionCalendar{weeks{contributionDays{date weekday contributionLevel}}}}}}"""


def fetch_weeks(login, token):
    request = urllib.request.Request(
        "https://api.github.com/graphql",
        data=json.dumps({"query": QUERY, "variables": {"login": login}}).encode(),
        headers={"Authorization": f"Bearer {token}", "User-Agent": "maze-chase"},
    )
    with urllib.request.urlopen(request, timeout=30) as response:
        payload = json.load(response)
    if payload.get("errors") or not (payload.get("data") or {}).get("user"):
        sys.exit(f"GitHub API error: {payload.get('errors') or 'user not found'}")
    calendar = payload["data"]["user"]["contributionsCollection"]["contributionCalendar"]
    return calendar["weeks"]


def read_calendar(weeks):
    """Return {(column, row): level} and [(column, month name)]."""
    levels, months, last = {}, [], None
    for col, week in enumerate(weeks):
        for day in week["contributionDays"]:
            levels[(col, day["weekday"])] = LEVELS.index(day["contributionLevel"])
        month = datetime.date.fromisoformat(week["contributionDays"][0]["date"]).strftime("%b")
        if month != last:
            # Skip a label that would collide with the previous one.
            if months and col - months[-1][0] < 3:
                months.pop()
            months.append((col, month))
            last = month
    return levels, months


def neighbours(cell):
    c, r = cell
    return [(c + 1, r), (c - 1, r), (c, r + 1), (c, r - 1)]


def build_maze(cells, rng):
    """Keep a random spanning tree open, so every cell is always reachable."""
    start = min(cells)
    seen, stack, tree = {start}, [start], set()
    while stack:
        options = [n for n in neighbours(stack[-1]) if n in cells and n not in seen]
        if not options:
            stack.pop()
            continue
        nxt = rng.choice(options)
        tree.add(frozenset((stack[-1], nxt)))
        seen.add(nxt)
        stack.append(nxt)
    edges = sorted({tuple(sorted((a, b))) for a in cells for b in neighbours(a) if b in cells})
    walls = {frozenset(e) for e in edges
             if frozenset(e) not in tree and rng.random() < WALL_CHANCE}
    graph = {a: [b for b in neighbours(a) if b in cells and frozenset((a, b)) not in walls]
             for a in sorted(cells)}
    return graph, walls


def first_step(graph, start, goals, blocked=frozenset()):
    """First cell on a shortest path from start to any goal, or None."""
    queue, came = deque([start]), {start: None}
    while queue:
        cell = queue.popleft()
        if cell in goals and cell != start:
            while came[cell] != start:
                cell = came[cell]
            return cell
        for nxt in graph[cell]:
            if nxt not in came and nxt not in blocked:
                came[nxt] = cell
                queue.append(nxt)
    return None


def simulate(graph, commits, rng):
    """Play the game. Returns tracks indexed by tick."""
    cells = sorted(graph)
    last_col = max(c for c, _ in cells)

    def nearest_cell(c, r):
        return min(cells, key=lambda p: (abs(p[0] - c) + abs(p[1] - r), p))

    homes = [nearest_cell(*p) for p in
             [(last_col, 0), (last_col, 6), (last_col // 2, 0), (last_col // 2, 6)]]
    robot = nearest_cell(0, 3)
    heading = (1, 0)
    bugs = [{"frm": h, "to": h, "back": 0} for h in homes]
    left = set(commits)
    eaten = {robot: 0} if robot in left else {}
    left.discard(robot)
    path = [robot]
    bug_paths = [[h] for h in homes]
    bug_alive = [[True] for _ in homes]
    fixes, hungry, t = [], 0, 0

    while left and t < 6000:
        if t % 2 == 0:            # bugs take two ticks per cell
            for i, bug in enumerate(bugs):
                if bug["back"] > t:
                    continue
                if bug["back"]:
                    far = max(homes, key=lambda h: abs(h[0] - robot[0]) + abs(h[1] - robot[1]))
                    bug.update(frm=far, to=far, back=0)
                    continue
                bug["frm"] = bug["to"]
                ahead = nearest_cell(robot[0] + 5 * heading[0], robot[1] + 5 * heading[1])
                goal = [robot, ahead, None, min(left, key=lambda p: (
                    abs(p[0] - robot[0]) + abs(p[1] - robot[1]), p))][i]
                step = first_step(graph, bug["frm"], {goal}) if goal else None
                bug["to"] = step or rng.choice(graph[bug["frm"]])

        live = [b for b in bugs if not b["back"]]
        touching = {b[k] for b in live for k in ("frm", "to")}
        near = touching | {n for b in live for n in graph[b["to"]]}
        step = None
        if hungry < PATIENCE:
            step = first_step(graph, robot, left, near) or first_step(graph, robot, left, touching)
        step = step or first_step(graph, robot, left)
        heading = (step[0] - robot[0], step[1] - robot[1])
        robot = step
        t += 1
        hungry += 1
        path.append(robot)
        if robot in left:
            left.remove(robot)
            eaten[robot] = t
            hungry = 0

        for i, bug in enumerate(bugs):
            if not bug["back"] and robot in (bug["frm"], bug["to"]):
                bug["back"] = t + BUG_REST
                fixes.append((t, robot))
            if bug["back"]:
                # Hold still while fading out, then wait out of sight.
                bug_paths[i].append(bug_paths[i][-1])
                bug_alive[i].append(False)
            else:
                share = 0.5 if t % 2 else 1
                (c0, r0), (c1, r1) = bug["frm"], bug["to"]
                bug_paths[i].append((c0 + (c1 - c0) * share, r0 + (r1 - r0) * share))
                bug_alive[i].append(True)
    return {"robot": path, "bugs": bug_paths, "alive": bug_alive,
            "eaten": eaten, "fixes": fixes, "ticks": t}


def num(value):
    return f"{value:.3f}".rstrip("0").rstrip(".")


def centre(cell):
    return LEFT + cell[0] * PITCH + SIZE / 2, TOP + cell[1] * PITCH + SIZE / 2


def render(theme, levels, months, walls, game):
    colour = THEMES[theme]
    total = game["ticks"] + TAIL
    seconds = num(total * TICK)
    columns = max(c for c, _ in levels) + 1
    width, height = 2 * LEFT + columns * PITCH, TOP + 7 * PITCH + 8
    css, body = [], []

    def pct(tick):
        return num(100 * tick / total) + "%"

    def animate(name, frames, timing="linear"):
        css.append(f"@keyframes {name}{{" + "".join(f"{k}{{{v}}}" for k, v in frames) + "}")
        css.append(f".{name}{{animation:{name} {seconds}s {timing} infinite}}")

    def travel(name, path):
        frames = []
        for i, point in enumerate(path):
            if 0 < i < len(path) - 1:
                before, after = path[i - 1], path[i + 1]
                if (point[0] - before[0], point[1] - before[1]) == (after[0] - point[0], after[1] - point[1]):
                    continue
            x, y = centre(point)
            frames.append((pct(i), f"transform:translate({num(x)}px,{num(y)}px)"))
        frames.append(("100%", frames[-1][1]))
        animate(name, frames)

    def turn(name, path, style):
        frames, last = [], None
        for i in range(len(path) - 1):
            move = (path[i + 1][0] - path[i][0], path[i + 1][1] - path[i][1])
            # A jump back to a corner is not a turn.
            if move == (0, 0) or abs(move[0]) + abs(move[1]) > 1:
                continue
            look = ((move[0] > 0) - (move[0] < 0), (move[1] > 0) - (move[1] < 0))
            if look != last:
                frames.append((pct(i), style(look)))
                last = look
        if frames:
            animate(name, [("0%", frames[0][1])] + frames, "step-end")

    for cell, level in sorted(levels.items()):
        x, y = LEFT + cell[0] * PITCH, TOP + cell[1] * PITCH
        box = f'x="{x}" y="{y}" width="{SIZE}" height="{SIZE}" rx="3"'
        body.append(f'<rect {box} fill="{colour["levels"][0]}"/>')
        if level:
            name = f"c{cell[0]}-{cell[1]}"
            body.append(f'<rect class="{name}" {box} fill="{colour["levels"][level]}"/>')
            if cell in game["eaten"]:
                at = game["eaten"][cell]
                animate(name, [(f"0%,{pct(max(at - 0.4, 0))}", "opacity:1"),
                               (f"{pct(at + 0.2)},{pct(total - 4)}", "opacity:0"),
                               ("100%", "opacity:1")])
    for col, month in months:
        body.append(f'<text x="{LEFT + col * PITCH}" y="{TOP - 10}">{month}</text>')

    # Walls are drawn like circuit traces, with a solder pad on each loose end.
    gap, ends, trace = (PITCH - SIZE) / 2, {}, []
    for wall in sorted(tuple(sorted(w)) for w in walls):
        (c0, r0), (c1, _) = wall
        points = ([(c0 + 1, r0), (c0 + 1, r0 + 1)] if c1 > c0 else [(c0, r0 + 1), (c0 + 1, r0 + 1)])
        xy = [(LEFT + c * PITCH - gap, TOP + r * PITCH - gap) for c, r in points]
        trace.append("M{} {}L{} {}".format(*(num(v) for p in xy for v in p)))
        for p in xy:
            ends[p] = ends.get(p, 0) + 1
    body.append(f'<path d="{"".join(trace)}" stroke="{colour["wall"]}" stroke-width="1.4" '
                'stroke-linecap="round" fill="none"/>')
    pads = "".join(f'<circle cx="{num(x)}" cy="{num(y)}" r="1.7"/>'
                   for (x, y), count in sorted(ends.items()) if count == 1)
    body.append(f'<g fill="{colour["wall"]}">{pads}</g>')

    for i, (at, cell) in enumerate(game["fixes"]):
        x, y = centre(cell)
        animate(f"f{i}", [(f"0%,{pct(at - 0.5)}", "opacity:0;transform:scale(.2)"),
                          (pct(at), "opacity:1;transform:scale(.5)"),
                          (f"{pct(at + 5)},100%", "opacity:0;transform:scale(1.6)")])
        body.append(f'<g transform="translate({num(x)} {num(y)})"><circle class="f{i}" r="11" '
                    f'fill="none" stroke="{colour["eye"]}" stroke-width="1.6" opacity="0"/></g>')

    for i, path in enumerate(game["bugs"]):
        travel(f"b{i}", path)
        turn(f"t{i}", path, lambda d: "transform:rotate({}deg)".format(
            {(1, 0): 90, (-1, 0): 270, (0, 1): 180, (0, -1): 0}[d]))
        alive, frames = game["alive"][i], [("0%", "opacity:1")]
        for k in range(1, len(alive)):
            if alive[k] != alive[k - 1]:
                # Fade out in place; reappear only after arriving at the corner.
                start, end = (k - 1, k + 1) if alive[k - 1] else (k, k + 1)
                frames += [(pct(start), f"opacity:{int(alive[k - 1])}"),
                           (pct(end), f"opacity:{int(alive[k])}")]
        frames += [(pct(total - 8), f"opacity:{int(alive[-1])}"), (pct(total - 4), "opacity:0"),
                   ("100%", "opacity:1")]
        animate(f"v{i}", frames)
        x, y = centre(path[0])
        tint, ink = colour["bugs"][i], colour["ink"]
        body.append(
            f'<g class="b{i}" transform="translate({num(x)} {num(y)})"><g class="v{i}"><g class="t{i}">'
            f'<path class="legs" d="M-3-2L-6.5-4M-3.5 1H-7M-3 3.5L-6 6M3-2L6.5-4M3.5 1H7M3 3.5L6 6'
            f'M-1.5-5L-3-7.5M1.5-5L3-7.5" stroke="{tint}" stroke-width="1.1" stroke-linecap="round"/>'
            f'<ellipse cy="1" rx="4.2" ry="5" fill="{tint}"/><circle cy="-4" r="2.4" fill="{tint}"/>'
            f'<path d="M0-1.5V6" stroke="{ink}" stroke-width=".9"/>'
            f'<g fill="{ink}"><circle cx="-2" cy="1" r=".9"/><circle cx="2" cy="1" r=".9"/>'
            f'<circle cx="-1.7" cy="3.6" r=".7"/><circle cx="1.7" cy="3.6" r=".7"/></g></g></g></g>')

    travel("robot", game["robot"])
    turn("look", game["robot"], lambda d: f"transform:translate({num(d[0] * 1.2)}px,{num(d[1] * .8)}px)")
    animate("show", [(f"0%,{pct(total - 8)}", "opacity:1"), (pct(total - 4), "opacity:0"),
                     ("100%", "opacity:1")])
    x, y = centre(game["robot"][0])
    body.append(
        f'<g class="robot" transform="translate({num(x)} {num(y)})"><g class="show">'
        f'<path d="M0-6V-9M-7.5-1V2M7.5-1V2" stroke="{colour["body"]}" stroke-width="1.5" stroke-linecap="round"/>'
        f'<circle class="lamp" cy="-9.5" r="1.7" fill="{colour["eye"]}"/>'
        f'<rect x="-6.5" y="-6.5" width="13" height="13" rx="3.5" fill="{colour["body"]}"/>'
        f'<rect x="-4.8" y="-4" width="9.6" height="6.2" rx="2" fill="{colour["face"]}"/>'
        f'<g class="look" fill="{colour["eye"]}"><circle cx="-2" cy="-.9" r="1.3"/><circle cx="2" cy="-.9" r="1.3"/></g>'
        f'<path d="M-2 4.4H2" stroke="{colour["eye"]}" stroke-width="1.1" stroke-linecap="round"/></g></g>')

    css += ["text{font:10px -apple-system,'Segoe UI',Helvetica,Arial,sans-serif;fill:" + colour["text"] + "}",
            "@keyframes blink{50%{opacity:.25}}.lamp{animation:blink 1s infinite}",
            "@keyframes walk{50%{transform:scaleY(.8)}}.legs{animation:walk .3s infinite}",
            "@media(prefers-reduced-motion:reduce){*{animation:none!important}}"]
    return (f'<svg xmlns="http://www.w3.org/2000/svg" width="{width}" height="{height}" '
            f'viewBox="0 0 {width} {height}" role="img"><title>A robot collects a year of GitHub '
            f'contributions in a maze while four bugs chase it</title><style>{"".join(css)}</style>'
            f'{"".join(body)}</svg>\n')


def build(weeks, seed):
    rng = random.Random(seed)
    levels, months = read_calendar(weeks)
    graph, walls = build_maze(set(levels), rng)
    game = simulate(graph, {cell for cell, level in levels.items() if level}, rng)
    return levels, months, graph, walls, game


def main():
    if len(sys.argv) != 2:
        sys.exit(__doc__)
    weeks = fetch_weeks(os.environ["PROFILE_USER"], os.environ["GITHUB_TOKEN"])
    # Seeding with the newest day gives a new maze every day.
    levels, months, _, walls, game = build(weeks, weeks[-1]["contributionDays"][-1]["date"])
    os.makedirs(sys.argv[1], exist_ok=True)
    for theme in THEMES:
        with open(os.path.join(sys.argv[1], f"maze-{theme}.svg"), "w", encoding="utf-8") as out:
            out.write(render(theme, levels, months, walls, game))
    print(f"{len(game['eaten'])} contributions collected, {len(game['fixes'])} bugs fixed, "
          f"{(game['ticks'] + TAIL) * TICK:.0f}s loop")


if __name__ == "__main__":
    main()
