FROM node:24.24.0-bookworm-slim@sha256:115c0283a4266dd3efe6c0cd3841738842d8fd66fb8b4fd2eebbaee2ff7d27b8 AS build
WORKDIR /srv
COPY package*.json ./
RUN npm ci --no-audit --no-fund
COPY . .
RUN npm run build

FROM node:24.24.0-bookworm-slim@sha256:115c0283a4266dd3efe6c0cd3841738842d8fd66fb8b4fd2eebbaee2ff7d27b8
WORKDIR /srv
ENV NODE_ENV=production HOME=/tmp
COPY --from=build /srv/dist dist/
COPY --from=build /srv/node_modules/zod node_modules/zod/
COPY package.json server.ts container.ts ./
USER 10002:10002
EXPOSE 8080
HEALTHCHECK --interval=10s --timeout=3s --retries=4 CMD ["node","-e","fetch('http://127.0.0.1:8080/ready').then(r=>process.exit(r.ok?0:1))"]
CMD ["node","container.ts"]
