FROM node:24-bookworm-slim AS node

FROM mcr.microsoft.com/playwright/python:v1.58.0-noble
COPY --from=node /usr/local/bin/node /usr/local/bin/node
COPY --from=node /usr/local/lib/node_modules /usr/local/lib/node_modules
RUN ln -s ../lib/node_modules/npm/bin/npm-cli.js /usr/local/bin/npm \
 && ln -s ../lib/node_modules/npm/bin/npx-cli.js /usr/local/bin/npx
RUN apt-get update && apt-get install -y --no-install-recommends fonts-inter fonts-noto-cjk && rm -rf /var/lib/apt/lists/*
RUN pip install --no-cache-dir playwright==1.58.0
USER pwuser
WORKDIR /work
COPY --chown=pwuser record.py frames.py /opt/sandbox/
ENTRYPOINT ["bash", "-c", "cd /work/exp && if [ -f setup.sh ]; then bash setup.sh; fi && python /opt/sandbox/record.py"]
