# Frontend image, built in three stages so the final image only holds what it needs.

# Stage 1 - install exact dependency versions from package-lock.json.
FROM node:20-alpine AS deps
WORKDIR /app
COPY package.json package-lock.json ./
RUN npm ci

# Stage 2 - build the Next.js app.
FROM node:20-alpine AS build
WORKDIR /app
# NEXT_PUBLIC_* values are baked into the JavaScript at build time, so the API URL
# is a build argument (set in docker-compose.yml), not a runtime variable.
ARG NEXT_PUBLIC_API_URL=http://localhost:8000
ENV NEXT_PUBLIC_API_URL=$NEXT_PUBLIC_API_URL NEXT_TELEMETRY_DISABLED=1
COPY --from=deps /app/node_modules ./node_modules
COPY . .
RUN npm run build

# Stage 3 - run. output: "standalone" (next.config.ts) produces a minimal server.js
# with only the node_modules it uses, so no npm install is needed here.
FROM node:20-alpine AS run
WORKDIR /app
ENV NODE_ENV=production NEXT_TELEMETRY_DISABLED=1 PORT=3000 HOSTNAME=0.0.0.0
COPY --from=build /app/.next/standalone ./
COPY --from=build /app/.next/static ./.next/static
COPY --from=build /app/public ./public
EXPOSE 3000
CMD ["node", "server.js"]
