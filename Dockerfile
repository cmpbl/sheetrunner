# --- Client build -----------------------------------------------------------
FROM --platform=$BUILDPLATFORM node:22-bookworm-slim AS client
WORKDIR /app/client
COPY client/package.json client/package-lock.json ./
RUN npm ci
COPY client/ ./
RUN npm run build

# --- Runtime: Python server + Audiveris -------------------------------------
# Audiveris publishes an x86_64 Ubuntu 24.04 package, so the image is amd64
# (Docker Desktop on Apple Silicon runs it under emulation). The package's
# post-install script only adds desktop menu and file-type entries, which fail
# without a desktop, so it is installed without that script. Audiveris also
# loads GTK 3 at startup, which the package does not list as a dependency.
FROM --platform=linux/amd64 ubuntu:24.04
ARG AUDIVERIS_VERSION=5.11.0
ENV DEBIAN_FRONTEND=noninteractive

RUN apt-get update \
 && apt-get install -y --no-install-recommends python3 python3-venv ca-certificates curl \
 && curl -fsSL -o /tmp/audiveris.deb \
      "https://github.com/Audiveris/audiveris/releases/download/${AUDIVERIS_VERSION}/Audiveris-${AUDIVERIS_VERSION}-ubuntu24.04-x86_64.deb" \
 && apt-get install -y --no-install-recommends libgtk-3-0t64 \
      $(dpkg-deb -f /tmp/audiveris.deb Depends | sed 's/([^)]*)//g; s/,/ /g') \
 && dpkg --unpack /tmp/audiveris.deb \
 && rm /var/lib/dpkg/info/audiveris.postinst \
 && dpkg --configure audiveris \
 && rm -rf /tmp/audiveris.deb /var/lib/apt/lists/*

WORKDIR /app
COPY server/requirements.txt server/
RUN python3 -m venv server/env && server/env/bin/pip install --no-cache-dir -r server/requirements.txt
COPY server/ server/
COPY examples/ examples/
COPY --from=client /app/client/dist client/dist
COPY docker-entrypoint.sh /usr/local/bin/docker-entrypoint.sh

ENV AUDIVERIS_CMD=/opt/audiveris/bin/Audiveris \
    SHEETRUNNER_LIBRARY=/data/library \
    SHEETRUNNER_ANALYSIS=/data/analysis \
    SHEETRUNNER_METADATA=/data/metadata.json \
    HOST=0.0.0.0 \
    PORT=8080

EXPOSE 8080
ENTRYPOINT ["docker-entrypoint.sh"]
