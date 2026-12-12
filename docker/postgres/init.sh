set -euo pipefail
psql -v ON_ERROR_STOP=1 -U "$POSTGRES_USER" -v airflow_pw="$AIRFLOW_DB_PASSWORD" <<'SQL'
create role airflow login password :'airflow_pw';
create database airflow owner airflow;
create database warehouse;
SQL
