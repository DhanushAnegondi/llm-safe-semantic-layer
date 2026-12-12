# PostgreSQL 17 source cards (M0.2a)
Fetched 2026-12-12. All pages: PostgreSQL 17 docs (footer "17.12").

## PG-1 enable RLS, default deny
claim: With RLS enabled all access needs a policy; no policy means no rows.
url: https://www.postgresql.org/docs/17/ddl-rowsecurity.html
version: 17.12
fetched: 2026-12-12
quote: "If no policy exists for the table, a default-deny policy is used, meaning that no rows are visible or can be modified."

## PG-2 owner bypass and FORCE
claim: Table owner bypasses RLS unless FORCE ROW LEVEL SECURITY; superusers and BYPASSRLS roles always bypass.
url: https://www.postgresql.org/docs/17/ddl-rowsecurity.html
version: 17.12
fetched: 2026-12-12
quote: "Table owners normally bypass row security as well, though a table owner can choose to be subject to row security with ALTER TABLE ... FORCE ROW LEVEL SECURITY."
also quote: "Superusers and roles with the BYPASSRLS attribute always bypass the row security system when accessing a table."

## PG-3 policies on current_user and mapping table
claim: Policy can compare to current_user, or look up a mapping table keyed by current_user. Docs warn a mapping-table sub-SELECT can race under READ COMMITTED (fetch-tool paraphrase: unverified wording).
url: https://www.postgresql.org/docs/17/ddl-rowsecurity.html
version: 17.12
fetched: 2026-12-12
quote: "CREATE POLICY account_managers ON accounts TO managers USING (manager = current_user);"
also quote: "Policy expressions are run as part of the query and with the privileges of the user running the query"

## PG-4 USING vs WITH CHECK, permissive vs restrictive, NOBYPASSRLS default
claim: USING filters existing rows, WITH CHECK new rows; permissive policies OR together; new roles are NOBYPASSRLS by default.
url: https://www.postgresql.org/docs/17/sql-createpolicy.html
version: 17.12
fetched: 2026-12-12
quote: "Existing table rows are checked against the expression specified in `USING`, while new rows that would be created via `INSERT` or `UPDATE` are checked against the expression specified in `WITH CHECK`."
also quote: "All permissive policies which are applicable to a given query will be combined together using the Boolean "OR" operator."
also url: https://www.postgresql.org/docs/17/sql-createrole.html quote: "`NOBYPASSRLS` is the default."

## PG-5 SET ROLE and SET LOCAL
claim: After SET ROLE checks run as the named role (current_user changes, session_user stays); SET LOCAL lasts to end of transaction; session user needs the SET option on the role.
url: https://www.postgresql.org/docs/17/sql-set-role.html
version: 17.12
fetched: 2026-12-12
quote: "After `SET ROLE`, permissions checking for SQL commands is carried out as though the named role were the one that had logged in originally."
also url: https://www.postgresql.org/docs/17/sql-set.html quote: "The effects of `SET LOCAL` last only till the end of the current transaction, whether committed or not."
also quote: "The current session user must have the `SET` option for the specified _`role_name`_"
note: that RLS policies then evaluate current_user as the switched role follows from PG-3 + PG-5; the docs have no single sentence for it: unverified as one statement.

## PG-6 MERGE syntax, privileges, concurrency
claim: MERGE INTO t USING s ON cond WHEN MATCHED/NOT MATCHED ...; needs UPDATE/INSERT/DELETE privileges, no MERGE privilege; concurrency follows normal isolation rules and the page points to INSERT ... ON CONFLICT as the alternative when a concurrent INSERT can occur. The page does not name READ COMMITTED or unique-violation behaviour (Section 13.2 not fetched): unverified.
url: https://www.postgresql.org/docs/17/sql-merge.html
version: 17.12
fetched: 2026-12-12
quote: "You may also wish to consider using `INSERT ... ON CONFLICT` as an alternative statement which offers the ability to run an `UPDATE` if a concurrent `INSERT` occurs."
also quote: "There is no separate `MERGE` privilege."

## PG-7 INSERT ON CONFLICT
claim: DO UPDATE is atomic insert-or-update under concurrency; one command may not affect the same row twice (so dedup the batch first); excluded holds proposed row.
url: https://www.postgresql.org/docs/17/sql-insert.html#SQL-ON-CONFLICT
version: 17.12
fetched: 2026-12-12
quote: "`ON CONFLICT DO UPDATE` guarantees an atomic `INSERT` or `UPDATE` outcome; provided there is no independent error, one of those two outcomes is guaranteed, even under high concurrency."
also quote: "the command will not be allowed to affect any single existing row more than once; a cardinality violation error will be raised"

## PG-8 statement_timeout
claim: statement_timeout aborts long statements; 0 disables; do not set it globally in postgresql.conf (use per role/session/SET LOCAL).
url: https://www.postgresql.org/docs/17/runtime-config-client.html#GUC-STATEMENT-TIMEOUT
version: 17.12
fetched: 2026-12-12
quote: "Abort any statement that takes more than the specified amount of time."
also quote: "A value of zero (the default) disables the timeout."

## PG-9 read-only transactions
claim: default_transaction_read_only makes new transactions read-only; read-only transactions cannot alter non-temporary tables. A read-only role design (GRANT SELECT only) is not separately fetched: unverified from docs here.
url: https://www.postgresql.org/docs/17/runtime-config-client.html#GUC-DEFAULT-TRANSACTION-READ-ONLY
version: 17.12
fetched: 2026-12-12
quote: "A read-only SQL transaction cannot alter non-temporary tables."
