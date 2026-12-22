FROM node:20-alpine AS builder
WORKDIR /app
COPY package*.json ./
COPY vendor ./vendor
RUN npm ci
COPY . .
# Set to 1 to mark the build as a preview (banner on every page)
ARG VITE_TEST_VERSION=
RUN VITE_TEST_VERSION=$VITE_TEST_VERSION npm run build

FROM nginx:alpine
COPY --from=builder /app/dist /usr/share/nginx/html
COPY nginx.conf /etc/nginx/conf.d/default.conf
# Which backend container /api goes to (a preview deployment has its own)
ARG BACKEND_HOST=maketabs-backend
RUN sed -i "s#http://maketabs-backend:8000#http://${BACKEND_HOST}:8000#" /etc/nginx/conf.d/default.conf
EXPOSE 80
