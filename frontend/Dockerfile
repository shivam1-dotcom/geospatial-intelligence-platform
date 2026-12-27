FROM node:24-bookworm-slim@sha256:57701ab7c5e907b8a28c043c4ae5dad66156fc2016bc05602f07d688cf2c0202 AS build
WORKDIR /web
ENV NEXT_TELEMETRY_DISABLED=1 NODE_OPTIONS=--max-old-space-size=1536
COPY package*.json ./
RUN --mount=type=cache,target=/root/.npm,id=geomind-npm,sharing=locked \
    npm ci --no-audit --no-fund --fetch-retries=4 --fetch-timeout=600000
COPY . .
RUN npm run build

FROM nginx:1.30-alpine@sha256:83cc137be6094da4a311e2882a048eb15d463ff06250f4c05dd611d27468bdce
COPY nginx.conf /etc/nginx/nginx.conf
COPY --from=build /web/out/ /usr/share/nginx/html/
USER nginx
EXPOSE 8080
ENTRYPOINT ["nginx","-g","daemon off;"]
