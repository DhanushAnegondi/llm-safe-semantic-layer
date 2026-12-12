# Source card: sqlglot

Official sources: https://github.com/tobymao/sqlglot (README and source at tag `v30.40.0`), https://sqlglot.com (pdoc API docs, generated from the same docstrings; the docstring text below is read from the tag's source, files under `sqlglot/expressions/`).
Version: `sqlglot` 30.40.0 on PyPI (requires Python >= 3.9), tag `v30.40.0`. Fetched 2026-12-12.
Run check: every code shape below was executed against `sqlglot==30.40.0` in a throwaway venv; outputs quoted are from that run (scratch only, not committed). Docstrings are the documentation; the run output is marked "run".
Format per claim: claim / source / quote (verbatim, under 40 words). SG-n ids are for the M0.3 design to cite.

## A. Version and versioning

SG-1. Pin: SemVer-like but MINOR is already breaking. Pin `sqlglot>=30.40,<30.41` (or an exact version) and re-run the compiler tests on any bump.
source: https://github.com/tobymao/sqlglot#versioning
quote: "`MINOR` is incremented for backwards-incompatible changes."

SG-2. Install is pure Python with no dependencies (optional mypyc C extension).
source: https://github.com/tobymao/sqlglot (README intro)
quote: "SQLGlot is a no-dependency SQL parser, transpiler, optimizer, and engine."

## B. Builders

SG-3. Entry points: `sqlglot.select(*exprs)`, `sqlglot.from_`, `exp.select`, `exp.column(col, table)`, `exp.table_(name, db=, catalog=, alias=)`, `exp.func(name, *args)`, `exp.condition`. Builder methods return a NEW tree by default (`copy=True`); string args are parsed as SQL (`dialect=` can be passed).
source: README "Build and Modify SQL"; `sqlglot/expressions/builders.py:75` (`select`), `query.py:1246` (`from_`)
quote: "SQLGlot supports incrementally building SQL expressions"; "copy: if `False`, modify this expression instance in-place."
run: `exp.select("o.region", exp.func("SUM", exp.column("amount","o")).as_("revenue")).from_(exp.table_("orders", db="public", alias="o"))` -> `SELECT o.region, SUM(o.amount) AS revenue FROM public.orders AS o`

SG-4. `join(table, on=, using=, join_type=)`; `join_type` accepts `"left"`, `"full"`, etc.; `on` can be a string, an `exp.Condition`, or a list (ANDed). `where(*exprs)` appends AND-ed conditions; `group_by`, `having`, `order_by`, `limit` follow the same style.
source: `sqlglot/expressions/query.py:1464` (`join`), `:1282` (`group_by`), `:1565` (`having`), `:268` (`where`)
quote: "Select().select(\"*\").from_(\"tbl\").join(\"tbl2\", on=\"tbl1.y = tbl2.y\").sql()" and "Use `join_type` to change the type of join"
run: `.join(exp.table_("customers", alias="c"), on="o.cust_id = c.id", join_type="left")` -> `LEFT JOIN customers AS c ON o.cust_id = c.id`; chained `.where(a).where(b)` -> `WHERE a AND b`.
note: building the ON clause from a plain string means identifiers inside it are parsed text. The compiler should only put certified join column names there, via `exp.column(...).eq(exp.column(...))`, never user text.

SG-5. CTEs: `select.with_(alias, as_=<select or str>)` appends a CTE; call it once per CTE, order is preserved. The outer select then references the aliases by `from_("a")` and `join("b", ...)`.
source: `sqlglot/expressions/query.py:307`
quote: "Select().with_(\"tbl2\", as_=\"SELECT * FROM tbl\").select(\"x\").from_(\"tbl2\").sql()"
run: two CTEs `a`, `b` each grouped by `k`, then `exp.select(exp.func("COALESCE","a.k","b.k").as_("k"),"a.m1","b.m2").from_("a").join("b", on="a.k=b.k", join_type="full").with_("a", as_=cte1).with_("b", as_=cte2)` renders in postgres and bigquery both as `WITH a AS (SELECT k, SUM(x) AS m1 FROM t1 GROUP BY k), b AS (...) SELECT COALESCE(a.k, b.k) AS k, a.m1, b.m2 FROM a FULL JOIN b ON a.k = b.k`.

SG-6. Full outer join plus `COALESCE` of the shared dimension key is the pattern for a multi-fact metric query (one CTE per fact at the dimension grain, then join CTEs). Build it as above; this card documents only the API, the fan-out/grain policy is a design decision.

## C. Rendering and dialects

SG-7. `.sql(dialect="postgres")` and `.sql(dialect="bigquery")` render the same tree; Postgres and BigQuery are both listed as officially supported dialects. Optional `pretty=True`, `identify=True` (quote all identifiers).
source: README "Supported Dialects" table (rows `BigQuery | Official`, `Postgres | Official`)
quote: "BigQuery | Official"; "Postgres | Official"
run: string literal `it's` renders `'it''s'` in postgres and `'it\'s'` in bigquery (dialect-correct escaping); `exp.convert([1,2])` renders `ARRAY[1, 2]` in postgres but `[1, 2]` in bigquery.

SG-8. Identifier quoting: the builders do not quote by default (`SELECT o.region ...`); pass `identify=True` to `.sql()` for always-quoted identifiers, or build identifiers with `exp.to_identifier(name, quoted=True)`. Reserved-word safety is not guaranteed unquoted: design should quote (`identify=True`) in the final render; `identify=True` effect is shown by the optimizer example in the README ("SELECT ... FROM \"x\" AS \"x\"").
source: README "SQL Optimizer" output
quote: "FROM \"x\" AS \"x\""
note: the `identify` parameter of `Expr.sql` was not read as a quoted docstring in this run: unverified wording; behaviour of `qualify(identify=True)` is in SG-12.

## D. Safe literals (values never concatenated)

SG-9. Strings: `exp.Literal.string(value)` makes a string literal node; the generator escapes it for the target dialect. `exp.convert(py_value)` converts Python values: str -> string literal, int/float -> number, bool, None -> NULL, date/datetime -> typed literal, list -> `ARRAY(...)`, tuple -> `Tuple`.
source: `sqlglot/expressions/core.py:1794` (`Literal.string`), `:2464` (`convert`)
quote: "Convert a python value into an expression object." and "Raises an error if a conversion is not possible."
run: `exp.column("status","o").eq(exp.Literal.string("it's; DROP TABLE x"))` -> `o.status = 'it''s; DROP TABLE x'` (postgres): the payload stays inside one string literal.

SG-10. Gotcha: for `IN` lists do not pass a Python list to `convert` (it becomes an array constructor, `IN (ARRAY[1, 2])`). Use `exp.column(...).isin(1, 2)` or `.isin(*values)`, which gives `o.n IN (1, 2)`. Dates: `exp.column("d").between(exp.Literal.string("2026-01-01"), exp.Literal.string("2026-02-01"))` renders `d BETWEEN '2026-01-01' AND '2026-02-01'` (a string compared to a date column, which Postgres and BigQuery coerce; for strict typing cast with `exp.cast(lit, "date")`: not run).
source: `sqlglot/expressions/core.py:666,1436` (`isin`); run on 30.40.0
quote: none (behaviour from run; `isin` signature in source)

SG-11. Never f-string a user or LLM value into SQL text or into a string passed to builder methods (`where("x = " + v)` is parsed as SQL). Values from the LLM spec go only through `Literal.string`/`convert`/`isin`, and identifiers only after lookup in the certified model. The sqlglot docs do not state a security guarantee; this is our rule derived from SG-3 (strings are parsed) and SG-9.

## E. Parsing and validation

SG-12. `sqlglot.parse_one(sql, dialect=...)` returns an AST or raises `sqlglot.errors.ParseError` with structured `e.errors` (description, line, col). Use it to validate any SQL we did not build (e.g. a metric expression from the Ossie export, or the final rendered string round-trip). It checks syntax only, not that tables or columns exist and not that a statement is read-only (check `isinstance(tree, exp.Select)` yourself).
source: README "Parser Errors"
quote: "When the parser detects an error in the syntax, it raises a `ParseError`"
run: `parse_one("SELECT a FROM (SELECT", dialect="postgres")` -> `ParseError`.

SG-13. `sqlglot.optimizer.qualify.qualify(expression, schema=, dialect=, validate_qualify_columns=True, identify=True, expand_stars=True, ...)` resolves columns against a schema dict `{table: {col: type}}`, qualifies and quotes them, and (with `validate_qualify_columns=True`) raises `OptimizeError` for an unknown column.
source: `sqlglot/optimizer/qualify.py` (signature and docstring example `schema = {"tbl": {"col": "INT"}}`)
quote: "schema: dict[str, object] | Schema | None = None" and "validate_qualify_columns: bool = True"
run: `qualify(parse_one("SELECT a, SUM(b) FROM t GROUP BY a", dialect="postgres"), schema={"t":{"a":"int","b":"int"}}, dialect="postgres").sql("postgres")` -> `SELECT "t"."a" AS "a", SUM("t"."b") AS "_col_1" FROM "t" AS "t" GROUP BY "t"."a"`; unknown column `zz` -> `OptimizeError: Column 'zz' could not be resolved.`
note: qualify renames unaliased outputs (`_col_1`), so alias every projection yourself. Use it as a post-build assertion that every referenced table and column exists in the warehouse schema.

SG-14. Allow-list check without qualify: walk the tree with `tree.find_all(exp.Table)` / `exp.Column` and compare to the certified model. (The README "Metadata" section documents `find_all(exp.Column)` and `find_all(exp.Table)`.)
source: README "Metadata"
quote: "# find all tables (x, y, z)"

## F. Not verified

- `Expr.sql(identify=...)` and `pretty=` wording from a docstring; `sqlglot.com` HTML was not fetched (docstrings read from the tagged source instead).
- Cast of date strings (`exp.cast`) rendering per dialect (not run).
- BigQuery-specific identifier rules for backtick-quoted `project.dataset.table` names (not run beyond simple names).
