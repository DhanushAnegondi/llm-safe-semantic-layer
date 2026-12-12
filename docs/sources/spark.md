# Spark source cards (M0.2a)
Fetched 2026-12-12. Doc version shown on every page: Spark 4.3.0.

## SPK-1 start the Connect server
claim: Server starts with sbin/start-connect-server.sh. The page shows only --master for the persistent server; --packages is NOT shown on this page.
url: https://spark.apache.org/docs/latest/spark-connect-overview.html#download-and-start-spark-server-with-spark-connect
version: 4.3.0
fetched: 2026-12-12
quote: "run the `start-connect-server.sh` script to start Spark server with Spark Connect"

## SPK-2 --packages
claim: spark-submit takes Maven coordinates with --packages (resolves transitive deps). That start-connect-server.sh accepts --packages is unverified: the Connect page does not say it.
url: https://spark.apache.org/docs/latest/submitting-applications.html (section Advanced Dependency Management)
version: 4.3.0
fetched: 2026-12-12
quote: "Users may also include any other dependencies by supplying a comma-delimited list of Maven coordinates with `--packages`."

## SPK-3 JDBC driver on classpath
claim: The Postgres JDBC driver must be on the Spark classpath (server side with Connect).
url: https://spark.apache.org/docs/latest/sql-data-sources-jdbc.html
version: 4.3.0
fetched: 2026-12-12
quote: "To get started you will need to include the JDBC driver for your particular database on the spark classpath."

## SPK-4 client package and pairing
claim: Client is pip package pyspark-client, pinned to the server version. The page does not mention pyspark[connect]: unverified.
url: https://spark.apache.org/docs/latest/spark-connect-overview.html#use-spark-connect-in-standalone-applications
version: 4.3.0
fetched: 2026-12-12
quote: "install PySpark with `pip install pyspark-client==4.3.0`"
also quote: "Make sure to use the same version of the package as the Spark version you downloaded previously."

## SPK-5 connect from Python, default port
claim: Client uses SparkSession.builder.remote("sc://localhost").getOrCreate(); default port 15002.
url: https://spark.apache.org/docs/latest/spark-connect-overview.html#configure-client-server-connection
version: 4.3.0
fetched: 2026-12-12
quote: "By default, the REPL will attempt to connect to a local Spark Server on port 15002."

## SPK-6 what runs server side
claim: Client only builds unresolved logical plans; execution and optimisation run on the server; results return as Arrow batches. So files read and JDBC writes happen on the server (paths and driver are server-side).
url: https://spark.apache.org/docs/latest/spark-connect-overview.html#how-spark-connect-works
version: 4.3.0
fetched: 2026-12-12
quote: "The Spark Connect client translates DataFrame operations into unresolved logical query plans which are encoded using protocol buffers."
also quote: "The Spark Connect endpoint embedded on the Spark Server receives and translates unresolved logical plans into Spark's logical plan operators."
note: the "paths are server-side" consequence is our inference from these quotes: unverified as a stated sentence.

## SPK-7 JSON lines
claim: spark.read.json expects one JSON object per line; multiLine=true for pretty-printed files.
url: https://spark.apache.org/docs/latest/sql-data-sources-json.html
version: 4.3.0
fetched: 2026-12-12
quote: "Each line must contain a separate, self-contained valid JSON object."

## SPK-8 explicit schema
claim: UNSUPPORTED by pages read. sql-data-sources-json.html only describes inference; the DataFrameReader.schema API page fetch was truncated and not read. Pages checked: sql-data-sources-json.html, api/python/reference/pyspark.sql/api/pyspark.sql.DataFrameReader.schema.html. Status: unverified.

## SPK-9 JDBC write options
claim: Write via .format("jdbc") with url, dbtable, user, password; batchsize default 1000 (write only); truncate default false and only applies with SaveMode.Overwrite.
url: https://spark.apache.org/docs/latest/sql-data-sources-jdbc.html#data-source-option
version: 4.3.0
fetched: 2026-12-12
quote: "The JDBC batch size, which determines how many rows to insert per round trip. This can help performance on JDBC drivers. This option applies only to writing."
also quote: "When `SaveMode.Overwrite` is enabled, this option causes Spark to truncate an existing table instead of dropping and recreating it."
note: the page documents no save-mode table beyond truncate row; Spark MERGE is not on the SQL guide page (https://spark.apache.org/docs/latest/sql-programming-guide.html): unsupported, and the design merges in Postgres (see postgres.md PG-6).
note (fact-check M0.2): the same page says PostgresDialect does not support `truncate`, so Overwrite on Postgres drops and recreates the table; write staging with Append after an explicit TRUNCATE instead.
