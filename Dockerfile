FROM python:3.12-slim
RUN apt-get update && apt-get install -y --no-install-recommends build-essential libpq-dev && rm -rf /var/lib/apt/lists/*
WORKDIR /app
COPY . /app
ENV SETUPTOOLS_SCM_PRETEND_VERSION=2.7.1
RUN python -m venv /app/pyenv && /app/pyenv/bin/pip install --no-cache-dir -e . -c constraints.txt
ENV XDG_CONFIG_HOME=/data/config CELERP_DATA_DIR=/data/files PORT=8080
EXPOSE 8080
CMD ["sh", "-c", "/app/pyenv/bin/celerp init --db-url \"$DATABASE_URL\" --no-start; exec /app/pyenv/bin/celerp start"]
