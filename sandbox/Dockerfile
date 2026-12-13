FROM node:24-bookworm-slim AS node

FROM mcr.microsoft.com/playwright/python:v1.58.0-noble
ARG TARGETARCH
COPY --from=node /usr/local/bin/node /usr/local/bin/node
COPY --from=node /usr/local/lib/node_modules /usr/local/lib/node_modules
RUN ln -s ../lib/node_modules/npm/bin/npm-cli.js /usr/local/bin/npm \
 && ln -s ../lib/node_modules/npm/bin/npx-cli.js /usr/local/bin/npx
RUN apt-get update && apt-get install -y --no-install-recommends fonts-inter fonts-noto-cjk build-essential && rm -rf /var/lib/apt/lists/*
RUN pip install --no-cache-dir playwright==1.58.0

# Go (latest stable when pinned) and Rust (rustup minimal profile, stable).
# Network is needed here and in a steps.toml `fetch` phase only; `digest term`
# runs the steps themselves with --network none.
ARG GO_VERSION=1.27.5
ARG GO_SHA256_arm64=6646f0fca41f88090aef3ebbfc2b93a80b33c329f16f8a140302809eea0ebbdb
ARG GO_SHA256_amd64=174b28eaedab04ef98bf14ee72d24122d14f66fcde618c76028b61d9f88fff91
ARG RUST_VERSION=1.100.1
RUN set -eu; arch="${TARGETARCH:-arm64}"; \
    eval "sum=\$GO_SHA256_$arch"; \
    curl -fsSL "https://go.dev/dl/go${GO_VERSION}.linux-${arch}.tar.gz" -o /tmp/go.tgz; \
    echo "$sum  /tmp/go.tgz" | sha256sum -c -; \
    tar -C /usr/local -xzf /tmp/go.tgz; rm /tmp/go.tgz
ENV RUSTUP_HOME=/opt/rustup CARGO_HOME=/opt/cargo
RUN curl -fsSL https://sh.rustup.rs | sh -s -- -y --no-modify-path --profile minimal --default-toolchain "${RUST_VERSION}" \
 && chmod -R a+rX /opt/rustup /opt/cargo
ENV PATH=/usr/local/go/bin:/opt/cargo/bin:$PATH GOTOOLCHAIN=local GOFLAGS=-modcacherw
# Prebuilt standard library cache; `term.py` copies it to a fresh GOCACHE per side.
RUN GOCACHE=/opt/gocache go build std && chmod -R a+rX /opt/gocache

USER pwuser
WORKDIR /work
COPY --chown=pwuser record.py frames.py term.py /opt/sandbox/
ENTRYPOINT ["bash", "-c", "cd /work/exp && if [ -f setup.sh ]; then bash setup.sh; fi && python /opt/sandbox/record.py"]
