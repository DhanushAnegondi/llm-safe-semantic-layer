from lib import GREY, MUST, TEAL, Fig

f = Fig(
    "fig-4-selector-vs-ao",
    "Selector versus Auto Ontology free SQL",
    "On the same 50 questions the selector scores 45 to 47 numeric matches and Auto Ontology free SQL scores 11; first_try_valid and exact_spec_match per eval version v2 to v5.",
    1456,
    960,
)
f.text(384, 58, "Same 50 questions", 34, 700)
f.text(384, 96, "(numeric match, higher is better)", 24, 400, GREY, italic=True)
f.text(1088, 58, "Eval versions v2 to v5", 34, 700)
f.text(1088, 96, "(150 questions, 3 runs, means)", 24, 400, GREY, italic=True)
f.line([(728, 140), (728, 840)], 3, "3,9")
# left bars: 11 px per question
X0, U = 60, 11
rows = [
    ("Auto Ontology free SQL", 11, "11 of 50", False),
    ("Selector v2", 47, "47 of 50", True),
    ("Selector v3, 3 runs", 45.7, "46, 45, 46 of 50", True),
    ("Selector v4, 3 runs", 47.0, "47, 48, 46 of 50", True),
    ("Selector v5, 3 runs", 47.7, "48, 47, 48 of 50", True),
]
for i, (name, n, lab, inside) in enumerate(rows):
    y = 170 + i * 120
    f.text(X0, y, name, 24, 700, "#000", "start")
    f.box(X0, y + 14, n * U, 52, TEAL, 0, rx=6)
    if inside:
        f.text(X0 + 16, y + 50, lab, 22, 700, "#fff", "start")
    else:
        f.text(X0 + n * U + 16, y + 50, lab, 22, 700, "#000", "start")
# right grouped bars
BASE, S = 760, 4
vers = [("v2", 86.0, 88.7), ("v3", 89.6, 90.7), ("v4", 99.3, 86.9), ("v5", 98.9, 92.4)]
DARK = "#b88a1e"
f.box(770, 150, 22, 22, TEAL, 0)
f.text(804, 170, "first_try_valid, target 95%", 20, 400, "#000", "start")
f.box(770, 184, 22, 22, MUST, 2)
f.text(804, 204, "exact_spec_match, target 90%", 20, 400, "#000", "start")
f.line([(760, BASE), (1416, BASE)], 3)
f.lab(1374, BASE - 95 * S + 7, "95%", "start")
f.lab(1374, BASE - 90 * S + 7, "90%", "start")
for i, (v, a, b) in enumerate(vers):
    gx = 772 + i * 150
    for j, (val, col) in enumerate([(a, TEAL), (b, MUST)]):
        bx = gx + j * 72
        h = val * S
        f.box(bx, BASE - h, 68, h, col, 0 if col == TEAL else 2)
        f.text(bx + 34, BASE - 16, f"{val:.1f}%", 20, 700, "#fff" if col == TEAL else "#000")
    f.text(gx + 70, BASE + 36, v, 26, 700)
f.line([(760, BASE - 95 * S), (1366, BASE - 95 * S)], 3, "10,6")
f.line([(760, BASE - 90 * S), (1366, BASE - 90 * S)], 3, "10,6")
f.lab(728, 890, "Selector picks from the certified catalog; AO's own ontology had no metric definitions.", size=22)
f.caption("(sources: CAPTIONS.md)", 940)
f.save()
