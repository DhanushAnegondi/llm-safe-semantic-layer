from lib import CREAM, GREY, MINT, Fig

f = Fig(
    "fig-2-trust",
    "Trusting AI-drafted semantics",
    "Auto Ontology drafts 12 datasets, 14 edges and 0 metrics; semlayer verify accepts 25 and rejects 1 invented key column; a person certifies 10 models and 11 metrics; verify --certified accepts 29 and rejects 0; the golden CI gate runs on semantic/.",
    1456,
    900,
)
f.heading("Trusting AI-drafted semantics", "(every proposal is checked against Postgres constraints)")
# arrows
f.arrow([(460, 200), (600, 200)])
f.lab(530, 178, "Ossie YAML")
f.arrow([(900, 180), (1010, 180)])
f.arrow([(900, 230), (950, 230), (950, 272), (1010, 272)])
f.arrow([(750, 260), (750, 420), (170, 420), (170, 540)])
f.lab(550, 452, "adds order_items, 11 metrics", "start")
f.box(385, 395, 150, 50, CREAM, 2)
f.text(460, 430, "a person", 22, 700)
f.arrow([(300, 595), (380, 595)])
f.arrow([(660, 595), (740, 595)])
f.arrow([(1040, 595), (1120, 595)])
# row 1
f.core(40, 140, 420, 120, "Auto Ontology", "nvidia", ["Nemotron draft"])
f.tabs(40, 260, 420, ["12 datasets", "14 edges", "0 metrics"], size=20)
f.box(600, 140, 300, 120, "#fff", 3)
f.text(750, 190, "semlayer", 28, 700)
f.text(750, 232, "verify", 18, 700, "#333", "middle", True)
f.chip(1010, 158, "accepted 25", 200, 44, "purple", 22)
f.chip(1010, 254, "rejected 1", 150, 36)
f.text(1180, 280, "invented key column", 20, 400, GREY, "start")
f.text(1180, 306, "line_number", 18, 700, "#7a1d1d", "start", True)
# row 2
f.box(40, 540, 260, 110, "#fff", 3)
f.text(170, 584, "certify", 28, 700)
f.text(170, 626, "origin: human", 18, 700, "#333", "middle", True)
f.card(380, 530, 280, 130, "semantic/ (git)", ["10 models", "11 metrics"])
f.box(740, 540, 300, 110, "#fff", 3)
f.text(890, 584, "verify", 28, 700)
f.text(890, 626, "--certified", 18, 700, "#333", "middle", True)
f.box(1120, 540, 296, 110, MINT, 3)
f.text(1268, 584, "golden CI gate", 24, 700)
f.text(1268, 626, "tests/golden", 18, 700, "#333", "middle", True)
f.chip(740, 690, "accepted 29, rejected 0", 300, 44, "purple", 22)
f.line([(40, 790), (1416, 790)], 2, "3,9")
f.caption("(sources: CAPTIONS.md)", 866)
f.save()
