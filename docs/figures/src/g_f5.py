from lib import CREAM, MINT, MUST, Fig

f = Fig(
    "fig-5-governance",
    "A one-line metric change fails CI with the per-slice delta",
    "A person changes the gmv measure in semantic/models/order.yaml; PR 1 runs GitHub Actions; golden and ci-gate fail while four other jobs pass; the log lists gmv total 36800 expected, 30000 got, delta -6800.",
    1456,
    880,
)
f.heading("A one-line change fails CI", "(PR #1: gmv gets a delivered filter; golden gate on semantic/)")
f.arrow([(240, 230), (330, 230)])
f.lab(285, 208, "edits")
f.arrow([(710, 230), (800, 230)])
f.lab(755, 208, "opens")
f.arrow([(1010, 230), (1070, 230)])
f.arrow([(1243, 350), (1243, 520), (1110, 520)])
f.lab(1257, 440, "job log", "start")
f.box(40, 170, 200, 120, CREAM, 2)
f.text(140, 222, "author", 26, 700)
f.lab(140, 258, "one line", size=20, fill="#333")
f.card(330, 160, 380, 140, "order.yaml", ["gmv: delivered_subtotal", "filter: status eq delivered"])
f.box(800, 170, 210, 120, "#fff", 3)
f.text(905, 222, "PR #1", 28, 700)
f.lab(905, 258, "not merged", size=20, fill="#333")
f.box(1070, 150, 346, 200, MINT, 3)
f.logo("github-actions", 1086, 160, 34)
f.text(1130, 186, "GitHub Actions", 24, 700, "#000", "start")
f.chip(1090, 210, "golden FAILED", 250, 36)
f.chip(1090, 256, "ci-gate FAILED", 250, 36)
f.chip(1090, 302, "4 jobs passed", 200, 36, "purple", 20)
rows = [
    ("metric", "slice", "expected", "got", "delta"),
    ("gmv", "total", "36800", "30000", "-6800"),
    ("gmv", "region:northeast", "19400", "17200", "-2200"),
    ("gmv", "region:southwest", "17400", "12800", "-4600"),
    ("average_order_value", "total", "1472", "1200", "-272"),
    ("net_sales", "total", "34600", "27800", "-6800"),
    ("gmv_rolling_2d", "day:2026-12-02", "36800", "30000", "-6800"),
]


def fmt(r):
    return f"{r[0]:<19} | {r[1]:<16} | {r[2]:<8} | {r[3]:<6} | {r[4]}".replace(" ", "\u00a0")


f.box(330, 440, 780, 240, MUST, 2)
f.box(330, 440, 780, 36, "#000", 0)
f.text(350, 465, fmt(rows[0]), 18, 700, "#fff", "start", True)
for i, r in enumerate(rows[1:]):
    f.text(350, 506 + i * 28, fmt(r), 18, 700, "#000", "start", True)
f.chip(330, 720, "golden tests: 1 failed, 13 passed", 430, 44, "purple", 22)
f.chip(790, 720, "18 delta rows in the log", 300, 44, "purple", 22)
f.caption("(sources: CAPTIONS.md)", 856)
f.save()
