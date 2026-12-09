# The hosted read-only query endpoint for the fictional Acme store (stores/acme.rl) and
# the account's scanned repositories (stores/repos.rl).
#
# Two relate serve processes answer the HTTP Query API and MCP on loopback ports, one per
# store, and foothold api answers Foothold's JSON API and its own MCP tools on another;
# Caddy is the one public port and sends /api/ and /foothold/ to foothold api, /repos/
# to the repositories store, /mcp to Relate's MCP on Acme and everything else to the
# HTTP Query API on Acme.
# Build from the repository root: docker build -f deploy/query/Dockerfile .

FROM caddy:2.11.9 AS caddy
FROM ghcr.io/astral-sh/uv:0.12.13 AS uv

# relate 1.5.0 for Linux needs glibc 2.39 or newer; trixie has 2.41.
FROM debian:trixie-slim

# The pin moves together with relate-db in pyproject.toml (tests/test_deploy.py checks).
ARG RELATE_VERSION=1.5.0
ARG RELATE_SIGNER=relate-release
ARG TARGETARCH

# python3 (3.13 on trixie) runs foothold api; git applies patches for /api/v1/check-patch.
RUN apt-get update \
 && apt-get install -y --no-install-recommends ca-certificates curl openssh-client python3 git \
 && rm -rf /var/lib/apt/lists/*

# The pinned install from relatedb.ai/docs/guides/agents/use-in-ci: the signature on
# SHA256SUMS against the release signing key, the signed first line naming the release,
# then the binary's SHA-256. Any failed check stops the build.
RUN set -eu; \
    asset="relate-linux-${TARGETARCH:-amd64}"; \
    base="https://github.com/relatedb/relate/releases/download/v${RELATE_VERSION}"; \
    mkdir /tmp/relate && cd /tmp/relate; \
    curl -sSfLO "$base/$asset"; \
    curl -sSfLO "$base/SHA256SUMS"; \
    curl -sSfLO "$base/SHA256SUMS.sig"; \
    echo "$RELATE_SIGNER ssh-ed25519 AAAAC3NzaC1lZDI1NTE5AAAAIHgv/GHY5mtv/HopH/J/T7KrTT7eOVFEG2ueT4iRKwbK $RELATE_SIGNER" > allowed_signers; \
    ssh-keygen -Y verify -f allowed_signers -I "$RELATE_SIGNER" -n "$RELATE_SIGNER" -s SHA256SUMS.sig < SHA256SUMS; \
    test "$(head -n 1 SHA256SUMS)" = "# $RELATE_SIGNER-version: v$RELATE_VERSION"; \
    grep "  $asset\$" SHA256SUMS | sha256sum -c -; \
    install -m 0755 "$asset" /usr/local/bin/relate; \
    cd / && rm -rf /tmp/relate

COPY --from=caddy /usr/bin/caddy /usr/local/bin/caddy

# Foothold itself, from uv.lock, with the api extra (Starlette, uvicorn, MCP).
COPY --from=uv /uv /usr/local/bin/uv
WORKDIR /opt/foothold
COPY pyproject.toml uv.lock README.md LICENSE NOTICE ./
COPY src ./src
RUN UV_PYTHON_DOWNLOADS=never UV_COMPILE_BYTECODE=1 UV_LINK_MODE=copy \
    uv sync --frozen --no-dev --extra api --no-editable --python /usr/bin/python3 \
 && rm -rf /root/.cache /usr/local/bin/uv
WORKDIR /

COPY deploy/query/Caddyfile /etc/foothold/Caddyfile
COPY deploy/query/start.sh /usr/local/bin/foothold-query
COPY deploy/query/watchdog.py /usr/local/bin/foothold-watchdog
COPY stores/acme.rl stores/acme-history.rl stores/repos.rl /srv/foothold/
COPY fixtures/acme /srv/foothold/input

RUN useradd --uid 10001 --no-create-home --shell /usr/sbin/nologin foothold \
 && chmod 0444 /srv/foothold/acme.rl /srv/foothold/acme-history.rl /srv/foothold/repos.rl \
 && chmod -R a-w /srv/foothold/input
USER foothold

ENV DO_NOT_TRACK=1 \
    XDG_CONFIG_HOME=/tmp/caddy \
    XDG_DATA_HOME=/tmp/caddy \
    PATH=/opt/foothold/.venv/bin:$PATH \
    PYTHONDONTWRITEBYTECODE=1 \
    PORT=10000 \
    FOOTHOLD_ORIGINS=https://foothold-demo.onrender.com \
    FOOTHOLD_HOSTS=foothold-query.onrender.com \
    FOOTHOLD_FEATURED_REPOS="PDGamerSG/foothold PDGamerSG/rocketride-server PDGamerSG/hindsight PDGamerSG/Reporter-to-Release PDGamerSG/interface-wars PDGamerSG/bookbrainz-site PDGamerSG/flagsmith PDGamerSG/releasegate"
EXPOSE 10000
CMD ["/usr/local/bin/foothold-query"]
