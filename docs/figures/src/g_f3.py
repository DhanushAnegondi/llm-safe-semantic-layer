from lib import GREY, MINT, Fig

f = Fig(
    "fig-3-question",
    "One question end to end",
    "Question q001 goes to the Claude selector, which can only fill enum fields with certified names; the validator asks back or rejects; the compiler writes SQL; the runner executes under the caller's role; the answer carries metric versions, sql_sha256 and data_as_of.",
    1456,
    1260,
)
f.text(728, 58, '"How many orders did we get in November 2026?"', 32, 400, "#000", italic=True)
f.lab(728, 94, "golden question q001", size=22)
CX, W = 60, 440
C = CX + W / 2
f.arrow([(C, 306), (C, 380)])
f.lab(C + 14, 350, "JSON spec", "start")
f.arrow([(C, 516), (C, 580)])
f.arrow([(C, 690), (C, 770)])
f.lab(C + 14, 736, "SQL + sql_sha256", "start")
f.arrow([(C, 880), (C, 980)])
f.lab(C + 14, 936, "rows", "start")
f.core(CX, 150, W, 120, "Claude selector", "claude", ["claude-haiku-5-5"])
f.tabs(CX, 270, W, ["certified enums", "no SQL"])
f.box(CX, 380, W, 136, "#fff", 3)
f.text(C, 422, "validator", 28, 700)
f.text(C, 462, "ask_back | reject | ok", 18, 700, "#333", "middle", True)
f.core(CX, 580, W, 110, "compiler", None, ["per-measure CTE"])
f.box(CX, 770, W, 110, "#fff", 3)
f.text(C, 812, "runner", 28, 700)
f.text(C, 852, "SET LOCAL ROLE, RLS", 18, 700, "#333", "middle", True)
f.box(CX, 980, W, 170, MINT, 3)
f.text(C, 1020, "stamped answer", 28, 700)
f.chip(CX + 20, 1040, "metric versions", 200, 40, "purple", 20)
f.chip(CX + 240, 1040, "sql_sha256", 180, 40, "purple", 20)
f.chip(CX + 130, 1094, "data_as_of", 180, 40, "purple", 20)
f.card(620, 150, 520, 150, "spec", ["metrics: [orders]", "group_by: []", "time_range: 2026-11-01..2026-12-01"])
f.arrow([(500, 210), (620, 210)])
f.arrow([(500, 448), (620, 448)])
f.chip(620, 430, "ask_back", 130, 36)
f.chip(770, 430, "unreachable", 170, 36)
f.text(620, 500, "e.g. delivery_fees by menu_item__category", 20, 400, GREY, "start")
f.card(620, 580, 520, 120, "SQL", ["union all, group by max", "one CTE per measure"])
f.arrow([(500, 635), (620, 635)])
f.card(620, 770, 330, 150, "analyst_northeast", ["2,389 orders", "northeast only"])
f.card(980, 770, 436, 150, "admin", ["25,909 orders", "all regions"])
f.arrow([(500, 800), (620, 800)])
f.arrow([(500, 850), (560, 850), (560, 935), (955, 935), (955, 845), (980, 845)])
f.chip(620, 950, "same sql_sha256: b69a583a...", 400, 44, "purple", 22)
f.lab(620, 1024, "orders v1, data_as_of 2026-12-13 02:00 UTC", "start", size=20)
f.lab(620, 1054, "hand SQL by region: total 25,909", "start", size=20)
f.caption("(sources: CAPTIONS.md)", 1230)
f.save()
