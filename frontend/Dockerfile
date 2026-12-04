# CHA-BAGAN OPS AI — operator console (React + Vite), served by nginx.
# Stage 1 builds the static bundle; stage 2 serves it and proxies /api to the backend.

FROM node:20-alpine AS build
WORKDIR /app
COPY package.json package-lock.json ./
RUN npm ci
COPY . .
# api.ts defaults to "/api", which nginx below forwards to the backend load balancer
RUN npm run build

FROM nginx:1.27-alpine
COPY nginx.conf /etc/nginx/conf.d/default.conf
COPY --from=build /app/dist /usr/share/nginx/html
EXPOSE 80
