FROM python:3.12-slim
RUN apt-get update && apt-get install -y --no-install-recommends build-essential libpq-dev curl && rm -rf /var/lib/apt/lists/*
WORKDIR /app
COPY . /app
ENV SETUPTOOLS_SCM_PRETEND_VERSION=2.7.1
RUN python -m venv /app/pyenv && /app/pyenv/bin/pip install --no-cache-dir -e . -c constraints.txt
# Celerp MCP from the private repo mrjluna/celerp-mcp. Skipped when no token is given at build time.
# To pull newer MCP code, redeploy without the build cache.
ARG CELERP_MCP_GH_TOKEN
ARG CELERP_MCP_REF=main
RUN if [ -n "$CELERP_MCP_GH_TOKEN" ]; then \
      curl -fsSL -u "x:$CELERP_MCP_GH_TOKEN" -o /tmp/celerp-mcp.zip "https://api.github.com/repos/mrjluna/celerp-mcp/zipball/$CELERP_MCP_REF" \
      && /app/pyenv/bin/pip install --no-cache-dir -c constraints.txt /tmp/celerp-mcp.zip \
      && rm -f /tmp/celerp-mcp.zip; \
    else echo "CELERP_MCP_GH_TOKEN not set: celerp-mcp not installed"; fi
ENV XDG_CONFIG_HOME=/data/config CELERP_DATA_DIR=/data/files PORT=8080
EXPOSE 8080 8090
# The MCP runs in the background (restarted if it stops) only when installed and MCP_SECRET is set.
CMD ["sh", "-c", "if [ -x /app/pyenv/bin/celerp-mcp ] && [ -n \"$MCP_SECRET\" ]; then (while true; do /app/pyenv/bin/celerp-mcp; sleep 5; done) & fi; /app/pyenv/bin/celerp init --db-url \"$DATABASE_URL\" --no-start; exec /app/pyenv/bin/celerp start"]
