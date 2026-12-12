FROM apache/airflow:3.4.1-python3.12
COPY --chown=airflow:0 pyproject.toml /tmp/build/pyproject.toml
COPY --chown=airflow:0 src /tmp/build/src
RUN pip install --no-cache-dir /tmp/build && rm -rf /tmp/build
