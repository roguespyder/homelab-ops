FROM node:24.24.0-alpine@sha256:deb5d6677935319519001805859a80efb24b45a7e9e291f574809f3b938eba6f AS build
WORKDIR /srv
COPY package*.json ./
RUN npm ci --no-audit --no-fund
COPY . .
RUN npm run build

FROM node:24.24.0-alpine@sha256:deb5d6677935319519001805859a80efb24b45a7e9e291f574809f3b938eba6f
RUN apk upgrade --no-cache
RUN rm -rf /usr/local/lib/node_modules/npm /usr/local/bin/npm /usr/local/bin/npx /opt/yarn* /usr/local/bin/yarn /usr/local/bin/yarnpkg
WORKDIR /srv
ENV NODE_ENV=production HOME=/tmp
COPY --from=build /srv/dist dist/
COPY --from=build /srv/node_modules/zod node_modules/zod/
COPY package.json server.ts container.ts ./
USER 10002:10002
EXPOSE 8080
HEALTHCHECK --interval=10s --timeout=3s --retries=4 CMD ["node","-e","fetch('http://127.0.0.1:8080/ready').then(r=>process.exit(r.ok?0:1))"]
CMD ["node","container.ts"]
