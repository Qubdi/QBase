# The QBase image: the API serves the built editor itself (see python-server/src/qbase_server/web.py), so there is one
# container, one port and no CORS to set up.
# Build from the repo root: docker build -f server/Dockerfile -t qubdi/qbase .
# (the ignore rules for this build are in Dockerfile.dockerignore beside this file)

# --- the editor ---
# Plain JavaScript, the same for every platform: built once, on the machine that runs the build (BUILDPLATFORM), and
# copied into each platform's image. Built per platform, the arm64 copy would run under emulation, many times slower.
FROM --platform=$BUILDPLATFORM node:24-alpine@sha256:44fce696f38ba8c987c4db89954051000bbd05ffd8d8659ba15ed4a8602e937f AS web
WORKDIR /usr/src/app
# the editor is the web/ folder of the repository; the build context is the repository root
COPY web/package.json web/package-lock.json ./
RUN npm ci
COPY web/ ./
RUN npx tsc -p tsconfig.image.json && npx vite build
# the licence texts of the packages bundled into the editor, served at /THIRD-PARTY-LICENSES.txt (before the next step,
# so it gets its .br and .gz too)
RUN node scripts/third-party-licenses.mjs . > dist/THIRD-PARTY-LICENSES.txt
# a .br and .gz beside each large file; the server sends those (see web.py)
RUN node scripts/precompress-web.mjs dist

# --- the Python packages ---
# Installed from uv.lock into a virtual environment that is copied as it is: the final image has no uv, pip or compiler.
FROM python:3.14-slim@sha256:f57c4c23b985d95deea5bc5249e2f9c8a512b4cc9d5d3fd31900cbd2f5f0a604 AS deps
RUN pip install --no-cache-dir uv
ENV UV_PROJECT_ENVIRONMENT=/opt/venv UV_COMPILE_BYTECODE=1 UV_LINK_MODE=copy
WORKDIR /app/python-server
COPY python-server/pyproject.toml python-server/uv.lock ./
# package = false: only the dependencies are installed, the code runs from src/
RUN uv sync --frozen --no-dev --no-install-project

# --- the image ---
FROM python:3.14-slim@sha256:f57c4c23b985d95deea5bc5249e2f9c8a512b4cc9d5d3fd31900cbd2f5f0a604
ENV PATH=/opt/venv/bin:$PATH \
    PYTHONPATH=/app/python-server/src:/app \
    PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1 \
    # the image is reached through the container network, so it listens on every interface
    HOST=0.0.0.0 \
    # the built editor the server serves; with it set, the API is under /api
    WEB_DIR=/app/web
# Microsoft ODBC Driver 18 for SQL Server: pyodbc reads SQL Server catalogs through it (the key's fingerprint is checked,
# the package version is pinned; the build tools are removed again). Needed at run time, not only at build time.
RUN apt-get update \
    && apt-get install -y --no-install-recommends ca-certificates curl gpg \
    && curl -fsSL https://packages.microsoft.com/keys/microsoft-2025.asc -o /tmp/microsoft.asc \
    && gpg --show-keys --with-colons /tmp/microsoft.asc | grep -q 'fpr:::::::::AA86F75E427A19DD33346403EE4D7792F748182B:' \
    && gpg --dearmor -o /usr/share/keyrings/microsoft-prod.gpg /tmp/microsoft.asc \
    && echo "deb [arch=amd64,arm64 signed-by=/usr/share/keyrings/microsoft-prod.gpg] https://packages.microsoft.com/debian/13/prod trixie main" > /etc/apt/sources.list.d/mssql-release.list \
    && apt-get update \
    && ACCEPT_EULA=Y apt-get install -y --no-install-recommends msodbcsql18=18.7.2.1-1 libgssapi-krb5-2 \
    && apt-get purge -y --auto-remove curl gpg \
    && rm -rf /var/lib/apt/lists/* /tmp/microsoft.asc /etc/apt/sources.list.d/mssql-release.list
WORKDIR /app/python-server
COPY --from=deps /opt/venv /opt/venv
COPY python-server/src ./src
# the Python port of shared/ (lint, drift, reconcile, schema descriptions): on PYTHONPATH as /app/qbase_shared
COPY qbase_shared /app/qbase_shared
COPY --from=web /usr/src/app/dist /app/web
# the licence and notice go with every copy of the image (Apache 2.0, section 4)
COPY LICENSE NOTICE /app/
LABEL org.opencontainers.image.licenses="Apache-2.0"
# nothing here writes to disk: run as an unprivileged user
RUN useradd --no-create-home --shell /usr/sbin/nologin --uid 10001 qbase
USER qbase
EXPOSE 3001
# the server answers /health once it is listening; a hung process shows as unhealthy
HEALTHCHECK --interval=30s --timeout=5s --start-period=20s --retries=3 \
    CMD ["python", "-c", "import os,sys,urllib.request as u\ntry:\n u.urlopen('http://127.0.0.1:'+os.environ.get('PORT','3001')+'/health',timeout=4)\nexcept Exception:\n sys.exit(1)"]
CMD ["python", "-m", "qbase_server"]
