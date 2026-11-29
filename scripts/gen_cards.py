"""Generate the self-hosted profile cards.

Emits two SVGs from a single GitHub GraphQL payload:

  cards/dashboard.svg  stats + language split + monthly activity (830x420)
  cards/streak.svg     total / current / longest streak (830x130)

Both adapt to the viewer's light or dark colour scheme, so they never show up
as dark slabs on a white profile.
"""

import datetime
import json
import math
import os
import sys

W = 830
FONT = "Segoe UI, Ubuntu, sans-serif"

DASHBOARD_H = 420
STREAK_H = 130

# Colours live in CSS classes instead of inline attributes so the light-mode
# media query can override them. Presentation attributes cannot be overridden
# by CSS in every engine, so keep them out of the shape elements.
STYLE = """<style>
  text{font-family:'Segoe UI', Ubuntu, sans-serif}
  .bg{fill:#0d1117}
  .fg{fill:#c9d1d9}
  .muted{fill:#8b949e}
  .accent{fill:#36BCF7}
  .divider{stroke:#21262d}
  .track{fill:#21262d}
  @media (prefers-color-scheme: light){
    .bg{fill:#ffffff}
    .fg{fill:#1f2328}
    .muted{fill:#57606a}
    .accent{fill:#0969da}
    .divider{stroke:#d0d7de}
    .track{fill:#eaeef2}
  }
</style>"""

source = sys.argv[1] if len(sys.argv) > 1 else "cards.json"
with open(source) as f:
    payload = json.load(f)

if "errors" in payload or payload.get("data", {}).get("user") is None:
    raise SystemExit(f"GitHub API error: {json.dumps(payload)[:300]}")

user = payload["data"]["user"]
coll = user["contributionsCollection"]
repos = [r for r in user["repositories"]["nodes"] if r is not None]


def esc(s):
    return str(s).replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")


def text(x, y, s, size=12, cls="muted", weight="400", anchor="middle"):
    return (
        f'<text x="{x:.1f}" y="{y:.1f}" text-anchor="{anchor}" font-size="{size}" '
        f'font-weight="{weight}" class="{cls}">{esc(s)}</text>'
    )


def est_w(s, size=12):
    """Rough advance-width estimate, good enough to lay out a legend row."""
    wide, narrow = set("MW@%"), set("il.,:;'|! ")
    total = 0.0
    for ch in s:
        if ch in wide:
            total += 10.5
        elif ch in narrow:
            total += 3.6
        elif ch.isupper():
            total += 8.2
        else:
            total += 7.0
    return total * size / 12


def divider(x1, y1, x2, y2):
    return f'<line x1="{x1:.1f}" y1="{y1:.1f}" x2="{x2:.1f}" y2="{y2:.1f}" class="divider" stroke-width="1"/>'


def save(name, height, inner, aria):
    os.makedirs("cards", exist_ok=True)
    svg = (
        f'<svg xmlns="http://www.w3.org/2000/svg" width="{W}" height="{height}" '
        f'viewBox="0 0 {W} {height}" role="img" aria-label="{esc(aria)}">\n'
        f"  {STYLE}\n"
        f'  <rect width="{W}" height="{height}" rx="6" class="bg"/>\n'
        f"{inner}\n</svg>\n"
    )
    with open(f"cards/{name}.svg", "w") as f:
        f.write(svg)
    print(f"cards/{name}.svg written ({len(svg)} bytes)")


# ---------------------------------------------------------------- data

total_stars = sum(r.get("stargazerCount") or 0 for r in repos)
commits = coll.get("totalCommitContributions") or 0
prs = coll.get("totalPullRequestContributions") or 0
issues = coll.get("totalIssueContributions") or 0
contributed_to = (user.get("repositoriesContributedTo") or {}).get("totalCount", 0)

lang_bytes = {}
lang_colors = {}
for r in repos:
    for edge in ((r.get("languages") or {}).get("edges") or []):
        node = edge["node"]
        if node and edge.get("size"):
            lang_bytes[node["name"]] = lang_bytes.get(node["name"], 0) + edge["size"]
            if node.get("color"):
                lang_colors.setdefault(node["name"], node["color"])

top = sorted(lang_bytes.items(), key=lambda kv: kv[1], reverse=True)[:5]
grand = sum(size for _, size in top) or 1
fallback = ["#3178c6", "#b07219", "#3572A5", "#a371f7", "#f1e05a"]

days = []
for week in coll["contributionCalendar"]["weeks"]:
    for d in week["contributionDays"]:
        days.append((datetime.date.fromisoformat(d["date"]), d["contributionCount"]))
days.sort(key=lambda d: d[0])

months = {}
for d, c in days:
    key = (d.year, d.month)
    months[key] = months.get(key, 0) + c
keys = sorted(months)[-12:]
vals = [months[k] for k in keys]

longest = 0
run = 0
for _, c in days:
    run = run + 1 if c > 0 else 0
    longest = max(longest, run)

current = 0
i = len(days) - 1
if i >= 0 and days[i][1] == 0:
    i -= 1
while i >= 0 and days[i][1] > 0:
    current += 1
    i -= 1

total = sum(c for _, c in days)

# ---------------------------------------------------------------- bands

PAD = 24
INNER = W - 2 * PAD

parts = []

# band 1 - headline stats
stats = [
    ("Stars", f"{total_stars:,}"),
    ("Commits this year", f"{commits:,}"),
    ("Pull requests", f"{prs:,}"),
    ("Issues", f"{issues:,}"),
    ("Contributed to", f"{contributed_to:,}"),
]
step = W / len(stats)
for idx, (lab, val) in enumerate(stats):
    cx = step * idx + step / 2
    parts.append(text(cx, 60, lab, 12))
    parts.append(text(cx, 104, val, 32, "accent", "600"))
    if idx:
        parts.append(divider(step * idx, 30, step * idx, 112))

# band 2 - language split
B2 = 130
parts.append(divider(PAD, B2, W - PAD, B2))
parts.append(text(PAD, B2 + 30, "Languages", 13, "fg", "600", "start"))
parts.append(text(W - PAD, B2 + 30, "share of code, by volume", 11, "muted", "400", "end"))

bar_y, bar_h, gap = B2 + 44, 12, 2
cursor = PAD
for idx, (name, size) in enumerate(top):
    seg_w = max((size / grand) * INNER - gap, 1.5)
    color = lang_colors.get(name) or fallback[idx % len(fallback)]
    parts.append(
        f'<rect x="{cursor:.1f}" y="{bar_y}" width="{seg_w:.1f}" height="{bar_h}" '
        f'rx="2.5" fill="{color}"/>'
    )
    cursor += seg_w + gap

chip_x = PAD
chip_y = B2 + 82
for idx, (name, size) in enumerate(top):
    color = lang_colors.get(name) or fallback[idx % len(fallback)]
    pct = f"{(size / grand) * 100:.1f}%"
    parts.append(
        f'<rect x="{chip_x:.1f}" y="{chip_y - 9}" width="9" height="9" rx="2" fill="{color}"/>'
    )
    parts.append(text(chip_x + 15, chip_y, name, 12, "fg", "400", "start"))
    pct_x = chip_x + 15 + est_w(name) + 6
    parts.append(text(pct_x, chip_y, pct, 12, "muted", "400", "start"))
    chip_x = pct_x + est_w(pct) + 26

parts.append(
    text(PAD, B2 + 112, f"{len(lang_bytes)} languages across {len(repos)} repositories", 11, "muted", "400", "start")
)

# band 3 - monthly activity
B3 = 260
parts.append(divider(PAD, B3, W - PAD, B3))
parts.append(text(PAD, B3 + 30, "Contributions per month", 13, "fg", "600", "start"))

plot_x0, plot_x1 = PAD + 8, W - PAD - 8
base_y, top_y = 386, 310
bw = (plot_x1 - plot_x0) / max(len(vals), 1)
vmax = max(vals) or 1
for i, v in enumerate(vals):
    h = (v / vmax) * (base_y - top_y)
    x = plot_x0 + i * bw + bw * 0.16
    parts.append(
        f'<rect x="{x:.1f}" y="{base_y - h:.1f}" width="{bw * 0.68:.1f}" '
        f'height="{h:.1f}" rx="3" class="accent"/>'
    )
    if v:
        parts.append(text(plot_x0 + i * bw + bw / 2, base_y - h - 7, f"{v:,}", 10))
    parts.append(
        text(plot_x0 + i * bw + bw / 2, base_y + 16, datetime.date(keys[i][0], keys[i][1], 1).strftime("%b"), 11)
    )
parts.append(divider(plot_x0, base_y, plot_x1, base_y))

save(
    "dashboard",
    DASHBOARD_H,
    "\n".join(parts),
    f"{total_stars} stars, {commits} commits this year, {prs} pull requests. "
    f"Top language {top[0][0] if top else 'n/a'}. {total:,} contributions over the last year.",
)

# ---------------------------------------------------------------- streak

cols = [
    (W / 6, f"{total:,}", "", "Total contributions"),
    (W / 2, str(current), "days" if current != 1 else "day", "Current streak"),
    (W * 5 / 6, str(longest), "days" if longest != 1 else "day", "Longest streak"),
]
parts = []
for idx, (cx, val, unit, lab) in enumerate(cols):
    parts.append(text(cx, 50, lab, 12))
    parts.append(text(cx, 90, val, 30, "accent", "600"))
    if unit:
        parts.append(text(cx, 110, unit, 12, "muted"))
    if idx:
        parts.append(divider(W / 3 * idx, 28, W / 3 * idx, 108))

save("streak", STREAK_H, "\n".join(parts), f"{current} day current streak, {longest} day longest streak")

print(
    f"stats: stars={total_stars} commits={commits} prs={prs} issues={issues} contributed={contributed_to}"
)
print(f"streak: current={current} longest={longest} | langs={len(lang_bytes)} | months={len(vals)}")
