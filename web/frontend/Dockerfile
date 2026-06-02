# Stage 1 — build
FROM node:20-alpine AS builder
WORKDIR /app
COPY package*.json ./
RUN npm ci
COPY . .
RUN npm run build

# Stage 2 — artifact only (frontend-deploy.sh extracts /dist via docker create + docker cp)
FROM alpine:3.20
COPY --from=builder /app/dist /dist
CMD ["sh"]
