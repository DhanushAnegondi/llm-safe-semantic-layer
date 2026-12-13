import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
PROPERTY = ["tests/property/test_no_double_count.py", "tests/property/test_compile_matrix.py"]
MUTANTS = [
    ("sum_of_groups: left join -> inner join in the model CTE", "src/semlayer/compiler.py",
     'cte = cte.join(_table(target, alias), on=on, join_type="left")',
     'cte = cte.join(_table(target, alias), on=on, join_type="inner")', PROPERTY),
    ("multi_alone: a model that lacks the measure contributes 0 instead of NULL", "src/semlayer/compiler.py",
     'exp.cast(exp.null(), "numeric").as_(c)', "exp.Literal.number(0).as_(c)", PROPERTY),
    ("row 6: ack before the batch is written", "src/foodflow/collector/consumer.py",
     "        writer.write_batch(bodies, datetime.now(UTC))\n        channel.basic_ack(last_tag, multiple=True)",
     "        channel.basic_ack(last_tag, multiple=True)\n        writer.write_batch(bodies, datetime.now(UTC))",
     ["tests/integration/test_collector_crash.py", "-k", "kill_after_fsync"]),
    ("row 7: recovery keeps the torn tail", "src/foodflow/collector/landing.py",
     "f.truncate(last_newline_end(f))", "pass",
     ["tests/integration/test_collector_crash.py", "-k", "torn_line"]),
    ("row 14: poison acked instead of dead-lettered", "src/foodflow/collector/consumer.py",
     "channel.basic_nack(method.delivery_tag, requeue=False)", "channel.basic_ack(method.delivery_tag)",
     ["tests/integration/test_collector_crash.py", "-k", "poison"]),
    ("row 9: last merged hour wins the status", "src/foodflow/load/sql/merge_fct_orders.sql",
     "case when t.order_id is null or i.last_seq > t.last_seq then i.status else t.status end as status",
     "i.status as status", ["tests/property/test_merge_order_independent.py"]),
]


def main() -> int:
    survivors = 0
    for name, path, old, new, pytest_args in MUTANTS:
        if sys.argv[1:] and not any(a in name for a in sys.argv[1:]):
            continue
        with tempfile.TemporaryDirectory(prefix="m21-mut-") as tmp:
            shutil.copytree(ROOT / "src", Path(tmp) / "src")
            target = Path(tmp) / path
            text = target.read_text()
            assert text.count(old) == 1, f"{name}: pattern found {text.count(old)} times"
            target.write_text(text.replace(old, new))
            env = {**os.environ, "PYTHONPATH": str(Path(tmp) / "src")}
            done = subprocess.run([sys.executable, "-m", "pytest", *pytest_args, "-x", "-q", "-p", "no:randomly"],
                                  cwd=ROOT, env=env, capture_output=True, text=True)
            verdict = "KILLED" if done.returncode == 1 else f"NOT KILLED (exit {done.returncode})"
            survivors += done.returncode != 1
            print(f"{verdict} | {name} | {done.stdout.strip().splitlines()[-1]}")
    return 1 if survivors else 0


if __name__ == "__main__":
    sys.exit(main())
