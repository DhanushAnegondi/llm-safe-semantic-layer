FROM python:3.12-slim
COPY pyproject.toml /tmp/build/pyproject.toml
COPY src /tmp/build/src
RUN pip install --no-cache-dir /tmp/build && rm -rf /tmp/build
WORKDIR /app
