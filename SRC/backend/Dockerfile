# API de Cotiza+ (FastAPI). La misma imagen sirve en local (docker compose) y en Railway.
FROM python:3.13-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1

WORKDIR /app

# Dependencias primero: se reutiliza esta capa mientras requirements.txt no cambie.
COPY requirements.txt .
RUN pip install -r requirements.txt

COPY . .

# Sin privilegios de administrador dentro del contenedor.
RUN useradd --create-home --uid 10001 cotiza && chown -R cotiza /app
USER cotiza

EXPOSE 8000

# Aplica las migraciones pendientes y levanta la API. Railway define PORT; en local se usa 8000.
# --proxy-headers: detrás del proxy HTTPS de Railway, las URL generadas usan https.
CMD ["sh", "-c", "alembic upgrade head && exec uvicorn app.main:app --host 0.0.0.0 --port ${PORT:-8000} --proxy-headers --forwarded-allow-ips='*'"]
