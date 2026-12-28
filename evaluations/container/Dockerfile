# The machine of one participant. It gets no copy of this repository, no key and no network except to the gateway.
# `python3 -m evaluations.operate build` makes it, with requirements.txt as the only file next to this one.
FROM ubuntu:24.04@sha256:541f4bc68ba6724c7bbf055e3f8e9fd1be134f690a5521a22e7904249ed82f09

ARG TARGETARCH
ARG CLAUDE_CODE
ARG CLAUDE_CODE_SHA512_amd64
ARG CLAUDE_CODE_SHA512_arm64

RUN apt-get update \
 && DEBIAN_FRONTEND=noninteractive apt-get install -y --no-install-recommends \
      ca-certificates curl git postgresql-16 procps python3 python3-venv ripgrep util-linux \
 && rm -rf /var/lib/apt/lists/* /var/lib/postgresql/16/main /etc/postgresql/16/main

# A certificate of a company's proxy may be needed to download. It isn't kept in the image.
COPY requirements.txt /opt/requirements.txt
RUN --mount=type=secret,id=ca,target=/tmp/ca.pem \
    set -eu; if [ -s /tmp/ca.pem ]; then export PIP_CERT=/tmp/ca.pem GIT_SSL_CAINFO=/tmp/ca.pem CURL_CA_BUNDLE=/tmp/ca.pem; fi; \
    python3 -m venv /opt/venv; \
    /opt/venv/bin/pip install --no-cache-dir -r /opt/requirements.txt; \
    case "$TARGETARCH" in amd64) name=x64 sum=$CLAUDE_CODE_SHA512_amd64;; arm64) name=arm64 sum=$CLAUDE_CODE_SHA512_arm64;; *) exit 1;; esac; \
    curl -fsSL -o /tmp/claude.tgz "https://registry.npmjs.org/@anthropic-ai/claude-code-linux-$name/-/claude-code-linux-$name-$CLAUDE_CODE.tgz"; \
    echo "$sum  /tmp/claude.tgz" | sha512sum -c -; \
    tar -xzf /tmp/claude.tgz -C /opt package/claude; \
    install -m 755 /opt/package/claude /usr/local/bin/claude; \
    rm -r /tmp/claude.tgz /opt/package

RUN useradd --create-home --uid 1001 --shell /bin/bash developer \
 && install -d -o developer -g developer /workspace /var/lib/postgresql-data

ENV PATH=/opt/venv/bin:/usr/lib/postgresql/16/bin:/usr/local/bin:/usr/bin:/bin LANG=C.UTF-8
USER developer
WORKDIR /workspace
