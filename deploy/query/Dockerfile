# The hosted read-only query endpoint for the fictional Acme store (stores/acme.rl).
#
# relate serve answers the HTTP Query API and MCP on loopback ports; Caddy is the one
# public port and sends /mcp to MCP and everything else to the HTTP Query API.
# Build from the repository root: docker build -f deploy/query/Dockerfile .

FROM caddy:2.11.9 AS caddy

# relate 1.5.0 for Linux needs glibc 2.39 or newer; trixie has 2.41.
FROM debian:trixie-slim

# The pin moves together with relate-db in pyproject.toml (tests/test_deploy.py checks).
ARG RELATE_VERSION=1.5.0
ARG RELATE_SIGNER=relate-release
ARG TARGETARCH

RUN apt-get update \
 && apt-get install -y --no-install-recommends ca-certificates curl openssh-client \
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
COPY deploy/query/Caddyfile /etc/foothold/Caddyfile
COPY deploy/query/start.sh /usr/local/bin/foothold-query
COPY stores/acme.rl /srv/foothold/acme.rl

RUN useradd --uid 10001 --no-create-home --shell /usr/sbin/nologin foothold \
 && chmod 0444 /srv/foothold/acme.rl
USER foothold

ENV DO_NOT_TRACK=1 \
    XDG_CONFIG_HOME=/tmp/caddy \
    XDG_DATA_HOME=/tmp/caddy \
    PORT=10000 \
    FOOTHOLD_ORIGINS=https://foothold-demo.onrender.com
EXPOSE 10000
CMD ["/usr/local/bin/foothold-query"]
