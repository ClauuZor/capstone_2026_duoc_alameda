# Frontend de Cotiza+ para el entorno local completo (docker compose).
# En producción el frontend se publica en Netlify (ver netlify.toml), que compila desde el código.

# 1) Compilación con Node
FROM node:22-alpine AS compilacion
WORKDIR /app
COPY package.json package-lock.json ./
RUN npm ci
COPY . .
# Vite incrusta estas variables en el JavaScript al compilar.
ARG VITE_API_BASE_URL=http://localhost:8000/api/v1
ENV VITE_API_MODE=http \
    VITE_ROUTER_MODE=browser \
    VITE_API_BASE_URL=${VITE_API_BASE_URL}
RUN npm run build

# 2) Servidor estático liviano
FROM nginx:1.27-alpine
COPY nginx.conf /etc/nginx/conf.d/default.conf
COPY --from=compilacion /app/dist /usr/share/nginx/html
EXPOSE 80
