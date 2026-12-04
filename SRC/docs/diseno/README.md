# Diagramas UML

Fuentes PlantUML (`.puml`) e imágenes (`.png`) de los diagramas del Documento 05 (Documento de Diseño). Cuando cambie el diseño, se edita el `.puml`, se regenera la imagen y ambos se suben en el mismo pull request.

| Fuente | Imagen | Diagrama |
| --- | --- | --- |
| `01a-casos-de-uso-consulta.puml` | `casos-de-uso-consulta.png` | Casos de uso, Épica 002 |
| `01b-casos-de-uso-ingesta.puml` | `casos-de-uso-ingesta.png` | Casos de uso, Épica 001 |
| `02-modelo-er.puml` | `modelo-er.png` | Modelo entidad-relación |
| `03a-clases-modelos.puml` | `clases-modelos.png` | Clases: modelos de datos |
| `03b-clases-servicios.puml` | `clases-servicios.png` | Módulos: servicios y API |
| `06-componentes.puml` | `componentes.png` | Componentes y comunicación entre servicios |
| `07-despliegue.puml` | `despliegue.png` | Despliegue: Railway, Netlify y Docker Compose |
| `10-hu01-detectar.puml` … `21-hu12-internet.puml` | `secuencia-hu01.png` … `secuencia-hu12.png` | Secuencia: una por historia de usuario (HU-01 a HU-12) |
| `22-revision-ia.puml` | `secuencia-revision.png` | Secuencia: revisión con IA de errores y duplicados |
| `23-crear-cotizacion.puml` | `secuencia-crear.png` | Secuencia: crear una cotización y descargarla en PDF |

`_estilo.iuml` define los colores y la tipografía comunes.

## Regenerar las imágenes

Con Docker (sin instalar Java):

```bash
cd SRC/docs/diseno
docker run --rm -v "$PWD:/data" -w /data plantuml/plantuml -tpng -charset UTF-8 "*.puml"
```

En Git Bash de Windows, anteponer `MSYS_NO_PATHCONV=1` y usar `$(pwd -W)` en lugar de `$PWD`. También sirve la extensión "PlantUML" de VS Code.

Los diagramas reflejan el sistema implementado (diciembre 2026): modelo **multiempresa**, conexión con Google Drive mediante **OAuth 2.0 por empresa**, **IA de respaldo** y revisión con Claude, y **atributos por rubro** en una columna JSON.
