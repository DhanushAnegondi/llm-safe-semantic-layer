from lib import CREAM, LAV, MINT, PERI, Fig

H = 2230
f = Fig(
    "stack",
    "As-built stack: LLM-safe semantic layer on a food delivery warehouse",
    "San Francisco sources and a simulator feed RabbitMQ, a collector, arrival-hour landing files, Airflow DAGs and a Spark Connect fold into Postgres 17; Auto Ontology drafts semantics that semlayer verifies and certifies into semantic/; Claude picks a JSON spec that a validator, compiler and runner turn into a stamped answer under the caller's role.",
    1456,
    H,
)
f.heading("As-built stack", "(LLM-safe semantic layer, AI-02)")


def plain(x, y, w, h, title, sub=None, logo=None, size=26):
    f.box(x, y, w, h, "#fff", 3)
    ty = y + 40
    if logo:
        f.logo(logo, x + 14, y + 12, 34)
        f.text(x + 60, ty, title, size, 700, "#000", "start")
    else:
        f.text(x + w / 2, ty, title, size, 700)
    if sub:
        f.text(x + w / 2, y + h - 22, sub, 18, 700, "#333", "middle", True)


# ---- sources (outside the compose frame)
SRC = [
    ("openstreetmap", "OpenStreetMap", "Overpass", 40),
    ("datasf", "DataSF", "zones", 280),
    ("themealdb", "TheMealDB", "menus", 520),
    ("openmeteo", "Open-Meteo", "weather archive", 760),
]
for lg, name, sub, x in SRC:
    f.box(x, 140, 220, 120, CREAM, 2)
    if lg == "themealdb":
        f.logo(lg, x + 30, 156, 160, 22)
        f.text(x + 110, 214, name, 22, 700)
    else:
        f.logo(lg, x + 12, 154, 30)
        f.text(x + 50, 178, name, 20, 700, "#000", "start")
    f.lab(x + 110, 246, sub, size=20, fill="#333")
f.box(1030, 140, 386, 120, CREAM, 2)
f.logo("python", 1044, 152, 34)
f.text(1090, 178, "simulator", 26, 700, "#000", "start")
f.text(1223, 232, "foodflow.simulator", 18, 700, "#333", "middle", True)

# ---- compose frame
f.line([(10, 300), (1446, 300), (1446, 1900), (10, 1900), (10, 300)], 3, "3,9")
f.logo("docker", 900, 310, 34)
f.text(944, 336, "docker compose", 22, 700, "#000", "start")

# ---- arrows first
for cx in (150, 390, 630, 870):
    f.arrow([(cx, 260), (cx, 360)])
f.lab(1237, 342, "confirms", "start")
f.arrow([(1223, 260), (1223, 360)])
f.arrow([(1223, 516), (1223, 600)])
f.lab(1237, 566, "consume", "start")
f.arrow([(1223, 736), (1223, 810)])
f.lab(1237, 782, "_CLOSED", "start", mono=True)
f.arrow([(1030, 865), (890, 865)])
f.lab(960, 846, "reads")
f.arrow([(725, 540), (725, 800)])
f.lab(739, 680, "orders_hourly", "start")
f.arrow([(150, 540), (150, 1080)])
f.lab(164, 800, "reference, weather", "start")
f.arrow([(725, 956), (725, 1080)])
f.lab(739, 1026, "one transaction", "start")
f.arrow([(1030, 1140), (950, 1140)])
f.lab(990, 1122, "writes")
f.arrow([(1330, 1670), (1330, 1260), (950, 1260)])
f.lab(1140, 1242, "SET LOCAL ROLE, RLS")
f.arrow([(200, 1330), (200, 1420)])
f.lab(214, 1386, "reads", "start")
f.arrow([(360, 1480), (500, 1480)])
f.lab(430, 1462, "Ossie YAML")
f.arrow([(800, 1480), (940, 1480)])
f.lab(870, 1462, "certify")
f.arrow([(1090, 1550), (1090, 1610), (360, 1610), (360, 1670)])
f.lab(725, 1592, "certified names only")
f.arrow([(180, 1725), (230, 1725)])
f.arrow([(490, 1725), (540, 1725)])
f.arrow([(770, 1725), (820, 1725)])
f.arrow([(1060, 1725), (1110, 1725)])

# ---- Airflow frame
f.box(30, 360, 920, 180, MINT, 3)
f.logo("airflow", 46, 370, 34)
f.text(90, 396, "Airflow 3.4", 26, 700, "#000", "start")
for x, name, sub in [
    (50, "reference_daily", "daily"),
    (280, "weather_hourly", "hourly"),
    (510, "orders_hourly", "hourly"),
    (740, "semantic_nightly", "AO, verify"),
]:
    f.box(x, 420, 200, 100, "#fff", 2)
    f.text(x + 100, 462, name, 18, 700, "#000", "middle", True)
    f.lab(x + 100, 498, sub, size=20, fill="#333")

# ---- right lane: stream
f.core(1030, 360, 386, 120, "RabbitMQ 4.3", "rabbitmq", ["orders.events.q"])
f.tabs(1030, 480, 386, ["quorum queue", "DLQ"])
plain(1030, 600, 386, 100, "collector", "write, fsync, then ack", "python")
f.tabs(1030, 700, 386, ["arrival-hour files"])
f.card(1030, 810, 386, 130, "arrival_hour=NN", ["part-c1-*.jsonl", "_CLOSED"])

# ---- Spark and Postgres
f.core(560, 800, 330, 120, "Spark 4.3", "spark", ["Connect fold"])
f.tabs(560, 920, 330, ["parse", "staging CSV"])
f.box(30, 1080, 920, 250, LAV, 5)
f.logo("postgres", 50, 1094, 44)
f.text(106, 1126, "Postgres 17", 30, 700, PERI, "start")
f.text(900, 1126, "warehouse", 18, 700, "#000", "end", True)
f.card(
    54,
    1160,
    430,
    150,
    "core",
    ["dim_restaurant, dim_courier", "fct_orders, fct_order_items", "fct_refunds, fct_weather_hourly"],
)
f.card(500, 1160, 430, 150, "ops", ["batch_log, alert", "dq_result, dimension_values"])
plain(1030, 1080, 386, 110, "obskit, dqkit", "ops.alert, ops.dq_result", "python")

# ---- semantic row
f.core(30, 1420, 330, 120, "Auto Ontology", "nvidia", ["Nemotron"])
plain(500, 1420, 300, 120, "semlayer", "verify, certify", None, 28)
f.card(940, 1410, 300, 140, "semantic/ (git)", ["models/*.yaml", "metrics.yaml"])

# ---- question row
f.box(30, 1670, 150, 110, CREAM, 2)
f.text(105, 1732, "question", 22, 700)
f.core(230, 1670, 260, 120, "Claude", "claude", ["JSON spec only"])
plain(540, 1670, 230, 110, "validator", "ask_back | reject")
plain(820, 1670, 240, 110, "compiler", "SQL from spec")
plain(1110, 1670, 290, 110, "runner", "SET LOCAL ROLE")
f.chip(555, 1800, "ask_back, reject", 200)
f.chip(1110, 1800, "stamped answer", 200, 40, "purple", 22)
f.lab(1400, 1872, "metric versions, sql_sha256, data_as_of", "end")

# ---- CI
f.line([(40, 1950), (1416, 1950)], 2, "3,9")
f.box(20, 2000, 250, 160, CREAM, 2)
f.logo("github-actions", 125, 2014, 40)
f.text(145, 2086, "GitHub Actions", 24, 700)
f.text(145, 2122, "ci.yml", 18, 700, "#333", "middle", True)
f.arrow([(270, 2080), (330, 2080)])
f.box(330, 1990, 1086, 180, MINT, 3)
f.text(350, 2026, "6 jobs (ci.yml)", 20, 700, "#000", "start")
x = 350
for s, w in [
    ("lint-unit", 140),
    ("dags", 100),
    ("integration-pg", 200),
    ("integration-engines", 250),
    ("golden", 120),
    ("ci-gate", 120),
]:
    f.box(x, 2056, w, 56, "#fff", 2)
    f.text(x + w / 2, 2091, s, 18, 700, "#000", "middle", True)
    x += w + 16
f.caption("(sources: CAPTIONS.md)", 2212)
f.save()
