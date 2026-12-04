# Despliegue de Cotiza+

| Entorno | Frontend | Backend | Base de datos |
| --- | --- | --- | --- |
| Local con Docker | nginx en `http://localhost:8080` | contenedor FastAPI en `http://localhost:8000` | PostgreSQL 17 en contenedor |
| Producción | **Netlify** | **Railway** (imagen del `Dockerfile`) | **PostgreSQL de Railway** |

La misma imagen del backend (`SRC/backend/Dockerfile`) se usa en local y en Railway: al arrancar aplica las migraciones pendientes (`alembic upgrade head`) y levanta la API en el puerto que define la plataforma (`PORT`, 8000 por defecto).

## 1. Local con Docker

Requisitos: Docker Desktop. Las claves se leen de `SRC/backend/.env` (copiar desde `.env.example`). La configuración de Docker está en `maquinasVirtuales/` (ver su `leeme.txt`).

```bash
docker compose -f maquinasVirtuales/docker-compose.yml up --build -d                               # db, backend y frontend
docker compose -f maquinasVirtuales/docker-compose.yml exec backend python -m app.cli seed-demo    # empresa y usuario de prueba
```

- App: http://localhost:8080 (usuario `demo@cotiza.test`, contraseña `demo1234`)
- API y documentación: http://localhost:8000/docs
- Detener: `docker compose -f maquinasVirtuales/docker-compose.yml down` (los datos quedan en el volumen `datos-postgres`; `down -v` los borra).

El `maquinasVirtuales/docker-compose.yml` reemplaza `DATABASE_URL`, `CORS_ORIGINS` y `FRONTEND_URL` para apuntar a sus propios contenedores.

## 2. Producción: backend y base de datos en Railway

1. **New Project → Deploy from GitHub repo** y elegir este repositorio.
2. En el servicio creado: **Settings → Root Directory = `SRC/backend`**. Railway toma `railway.json`: construye con el `Dockerfile` y revisa `/health`.
3. **New → Database → PostgreSQL**. En el servicio del backend, agregar la variable `DATABASE_URL = ${{Postgres.DATABASE_URL}}` (Railway entrega `postgresql://…`; la configuración fija el driver `psycopg2`).
4. Variables del backend (**Variables**):

| Variable | Valor |
| --- | --- |
| `SECRET_KEY` | `python -c "import secrets; print(secrets.token_urlsafe(48))"` |
| `ENCRYPTION_KEY` | `python -c "from cryptography.fernet import Fernet; print(Fernet.generate_key().decode())"` |
| `CORS_ORIGINS` | URL de Netlify, p. ej. `https://cotiza-plus.netlify.app` |
| `FRONTEND_URL` | La misma URL de Netlify |
| `GOOGLE_CLIENT_ID`, `GOOGLE_CLIENT_SECRET` | Cliente OAuth de Google Cloud |
| `GOOGLE_REDIRECT_URI` | `https://<servicio>.up.railway.app/google/callback` (registrarla igual en Google Cloud) |
| `ANTHROPIC_API_KEY` | Opcional: activa la IA de respaldo y la revisión |
| `INGESTA_INTERVALO_MINUTOS` | Opcional: revisar Drive cada N minutos (0 = solo manual) |

5. **Settings → Networking → Generate Domain** para obtener la URL pública.
6. Crear la empresa y el primer usuario desde la consola del servicio (**⋮ → Shell** o `railway run`):

```bash
python -m app.cli crear-empresa --nombre "Mi Empresa" --rut "76.543.210-3"
python -m app.cli crear-usuario --empresa-id 1 --email usuario@empresa.cl --nombre "Nombre"
```

> `ENCRYPTION_KEY` no debe cambiar después de conectar Google Drive: con otra clave no se pueden leer los tokens guardados y hay que volver a conectar.

## 3. Producción: frontend en Netlify

1. **Add new site → Import an existing project** y elegir el repositorio. Netlify toma `netlify.toml` (base `SRC/frontend`, comando `npm run build`, publica `dist`, redirige las rutas a `index.html`).
2. **Site configuration → Environment variables**: `VITE_API_BASE_URL = https://<servicio>.up.railway.app/api/v1`.
3. Desplegar. Cada cambio en la variable requiere un nuevo despliegue, porque Vite la incrusta al compilar.

## 4. Google Drive en producción

- En Google Cloud Console, agregar la URI de redirección de Railway y el dominio de Netlify en la pantalla de consentimiento.
- Mientras la app esté en modo **Prueba**, solo pueden conectar los usuarios agregados como testers y la conexión vence cada 7 días. Al publicarla, el permiso `drive.readonly` (restringido) muestra la advertencia de app no verificada hasta completar la verificación de Google.
