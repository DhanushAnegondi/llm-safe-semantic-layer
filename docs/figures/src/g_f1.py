from lib import CREAM, Fig

f = Fig(
    "fig-1-stream",
    "Stream path: no raw event in a database",
    "The simulator publishes with confirms to a RabbitMQ quorum queue; the collector writes, fsyncs and acks into an arrival-hour file closed by _CLOSED; a Spark Connect fold feeds one Postgres transaction that merges and runs the DQ gate, so a rerun changes 0 rows.",
    1456,
    860,
)
f.heading("No raw event in a database", "(197,485 events, folded one arrival hour at a time)")
# arrows first
f.arrow([(270, 230), (400, 230)])
f.lab(335, 208, "confirms")
f.arrow([(780, 230), (930, 230)])
f.lab(855, 208, "consume")
f.arrow([(1336, 326), (1336, 400), (205, 400), (205, 470)])
f.lab(690, 384, "hour closes: rename, _CLOSED")
f.arrow([(370, 535), (520, 535)])
f.lab(445, 513, "listed files")
f.arrow([(850, 535), (990, 535)])
f.lab(920, 513, "COPY")
# row 1
f.box(40, 170, 230, 120, CREAM, 2)
f.text(155, 218, "simulator", 26, 700)
f.lab(155, 254, "published 197,485", size=20, fill="#333")
f.core(400, 170, 380, 120, "RabbitMQ 4.3", "rabbitmq", ["orders.events.q"])
f.tabs(400, 290, 380, ["quorum queue", "DLQ 0"])
f.box(930, 170, 486, 120, "#fff", 3)
f.logo("python", 944, 182, 34)
f.text(990, 210, "collector", 28, 700, "#000", "start")
f.text(1173, 262, "batch 200 or 1 s", 18, 700, "#333", "middle", True)
f.tabs(930, 290, 486, ["write", "fsync", "then ack"])
# row 2
f.card(40, 470, 330, 130, "arrival_hour=00", ["33,181 lines", "_CLOSED"])
f.core(520, 470, 330, 120, "Spark 4.3", "spark", ["Connect fold"])
f.tabs(520, 590, 330, ["parse", "staging CSV"])
f.core(990, 470, 426, 120, "Postgres 17", "postgres", ["core.fct_orders"])
f.tabs(990, 590, 426, ["merge, dq_gate", "one transaction"])
# results
f.line([(40, 690), (1416, 690)], 2, "3,9")
f.chip(40, 730, "197,485 published = 197,485 landed", 480, 44, "purple", 22)
f.chip(560, 730, "DLQ 0", 120, 44, "purple", 22)
f.chip(720, 730, "39,946 orders", 210, 44, "purple", 22)
f.chip(970, 730, "rerun: 0 rows changed", 300, 44, "purple", 22)
f.caption("(sources: CAPTIONS.md)", 836)
f.save()
