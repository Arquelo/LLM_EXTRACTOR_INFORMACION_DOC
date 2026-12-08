# Manual de uso — API LLM Extractor

POC para extraer datos de una Constancia de Situación Fiscal (PDF o TXT) y devolverlos en JSON. El modelo corre en el mismo servicio (`llama3.2` vía Ollama).

Base URL:

```text
https://llmextractorinformaciondoc-production.up.railway.app
```

Documentación interactiva (Swagger): [https://llmextractorinformaciondoc-production.up.railway.app/docs](https://llmextractorinformaciondoc-production.up.railway.app/docs)

Hoy la API no pide clave (`"autenticacion": null` en `GET /`). Cuando más adelante se defina `API_KEY`, las rutas `/api/*` exigirán la cabecera `X-API-Key` o `Authorization: Bearer <clave>`. `/`, `/health` y `/docs` siguen abiertas.

## Antes de extraer

Comprueba que el modelo está listo:

```bash
curl.exe https://llmextractorinformaciondoc-production.up.railway.app/health
```

Respuesta actual del servicio:

```json
{
  "status": "ok",
  "modelo": "llama3.2",
  "extractor": "constancia_situacion_fiscal",
  "ollama": {
    "ok": true,
    "base_url": "http://127.0.0.1:11434",
    "modelo": "llama3.2",
    "modelo_disponible": true,
    "error": null
  }
}
```

| `status` | Qué significa |
| --- | --- |
| `ok` | Ollama responde y el modelo está descargado. Puedes extraer. |
| `degraded` | Ollama responde, pero el modelo todavía no está. Espera y vuelve a consultar `/health`. |
| `error` | Ollama no responde. La extracción va a fallar. |

La primera extracción después de un rato sin uso puede tardar, porque el modelo se vuelve a cargar en memoria. En CPU una constancia suele tardar decenas de segundos; el tope de espera del servidor es 300 segundos.

## Límites de carga

| Límite | Valor |
| --- | --- |
| Archivos por petición | 20 |
| Tamaño por archivo | 15 MiB (15 728 640 bytes) |
| Páginas leídas de un PDF | 50 |
| Caracteres leídos de un PDF | 120 000 |
| Formatos aceptados | `.pdf`, `.txt` |

Cualquier otro tipo de archivo se ignora. Si en el lote no queda ningún PDF o TXT, la API responde 400.

## Endpoints

| Método | Ruta | Para qué |
| --- | --- | --- |
| GET | `/` | Índice: enlaces y si hay autenticación |
| GET | `/health` | Estado de la API, el modelo y Ollama |
| GET | `/docs` | Swagger para probar desde el navegador |
| GET | `/api/extractors` | Extractor activo y los disponibles |
| POST | `/api/extract` | Sube uno o más PDF/TXT y extrae |
| POST | `/api/extract/muestras` | Corre el lote de muestras que va en el servidor |
| GET | `/api/report` | Último reporte de lote guardado |
| GET | `/api/results` | Lista los JSON guardados |
| GET | `/api/results/{nombre}` | Un JSON guardado |
| DELETE | `/api/results` | Borra los JSON guardados en el servidor |

Los JSON de resultados viven en el disco del contenedor. Un redeploy de Railway los borra.

### GET `/`

```json
{
  "servicio": "LLM Extractor",
  "health": "/health",
  "docs": "/docs",
  "extract": "POST /api/extract",
  "extractores": "GET /api/extractors",
  "autenticacion": null
}
```

`autenticacion` vale `"X-API-Key"` solo cuando el servicio tiene clave configurada.

### GET `/api/extractors`

```json
{
  "activo": "constancia_situacion_fiscal",
  "disponibles": ["constancia_situacion_fiscal"]
}
```

Ese es el único extractor de este POC. Si omites el campo `extractor` en la extracción, se usa el activo.

### POST `/api/extract`

`multipart/form-data`.

| Campo | Obligatorio | Descripción |
| --- | --- | --- |
| `files` | Sí | Uno o más PDF/TXT. Repite el campo por cada archivo. |
| `extractor` | No | Clave del extractor. Si no se envía, usa `constancia_situacion_fiscal`. |

Un archivo, con curl:

```bash
curl.exe -X POST "https://llmextractorinformaciondoc-production.up.railway.app/api/extract" -F "files=@constancia.pdf"
```

Varios archivos:

```bash
curl.exe -X POST "https://llmextractorinformaciondoc-production.up.railway.app/api/extract" -F "files=@uno.pdf" -F "files=@dos.txt"
```

En PowerShell:

```powershell
$form = @{ files = Get-Item ".\constancia.pdf" }
Invoke-RestMethod -Method Post -Uri "https://llmextractorinformaciondoc-production.up.railway.app/api/extract" -Form $form
```

En Swagger (`/docs`): abre `POST /api/extract`, pulsa **Try it out**, elige el archivo y **Execute**.

La respuesta 200 trae el resumen del lote y, en `resultados`, un objeto por archivo:

```json
{
  "extractor": "constancia_situacion_fiscal",
  "modelo": "llama3.2",
  "total": 1,
  "exitosos": 1,
  "parciales": 0,
  "fallidos": 0,
  "tasa_exito": 100.0,
  "tasa_parcial": 0.0,
  "tasa_fallo": 0.0,
  "reporte": {
    "extractor": "constancia_situacion_fiscal",
    "modelo": "llama3.2",
    "resumen": {
      "total": 1,
      "exitosos": 1,
      "parciales": 0,
      "fallidos": 0,
      "tasa_exito": 100.0,
      "tasa_parcial": 0.0,
      "tasa_fallo": 0.0
    },
    "resultados": []
  },
  "resultados": [
    {
      "archivo": "constancia.pdf",
      "extractor": "constancia_situacion_fiscal",
      "modelo": "llama3.2",
      "ok": true,
      "estado": "exito",
      "datos": {},
      "errores_validacion": [],
      "error": null
    }
  ]
}
```

`reporte.resultados` y `resultados` traen la misma lista. Las tasas son porcentajes con dos decimales.

Cada elemento de `resultados`:

| Campo | Significado |
| --- | --- |
| `archivo` | Nombre del archivo recibido |
| `ok` | `true` solo si `estado` es `exito` |
| `estado` | `exito`, `parcial` o `fallido` |
| `datos` | Campos extraídos. Puede venir incompleto si el estado no es `exito` |
| `errores_validacion` | Lista de `{campo, valor, motivo}` |
| `error` | Mensaje cuando la lectura, el modelo o el guardado fallan. `null` si no hubo error duro |

| `estado` | Criterio |
| --- | --- |
| `exito` | Los tres campos obligatorios son válidos y no hay errores de formato |
| `parcial` | Hay datos útiles, pero falta un obligatorio o algún formato es inválido |
| `fallido` | No se pudo leer el archivo, Ollama falló, el JSON no sirvió, o no hay datos útiles |

Errores HTTP de esta ruta:

| Código | Cuándo |
| --- | --- |
| 400 | No llegó ningún PDF/TXT, el archivo está vacío, supera 15 MiB, hay más de 20 archivos, o el `extractor` no existe |
| 404 | El extractor no encuentra un recurso que esperaba |
| 401 | Solo si más adelante se configura `API_KEY` y la clave no coincide |

El cuerpo de error es `{"detail": "..."}`.

### POST `/api/extract/muestras`

No recibe archivos. Procesa las muestras de texto que van dentro del servidor y devuelve el mismo formato que `POST /api/extract`.

```bash
curl.exe -X POST "https://llmextractorinformaciondoc-production.up.railway.app/api/extract/muestras"
```

Query opcional: `?extractor=constancia_situacion_fiscal`.

### GET `/api/report`

Devuelve el último reporte guardado, sin el envoltorio de tasas sueltas de `/api/extract`:

```json
{
  "extractor": "constancia_situacion_fiscal",
  "modelo": "llama3.2",
  "resumen": {
    "total": 1,
    "exitosos": 1,
    "parciales": 0,
    "fallidos": 0,
    "tasa_exito": 100.0,
    "tasa_parcial": 0.0,
    "tasa_fallo": 0.0
  },
  "resultados": []
}
```

Si todavía no se ha extraído nada: **404** con `"No hay reporte aún. Ejecuta /api/extract o /api/extract/muestras."`

### GET `/api/results`

```json
{
  "total": 1,
  "archivos": ["constancia.json"]
}
```

El nombre del JSON es el del archivo de origen, sin la extensión original. `reporte_lote.json` no aparece en esta lista.

### GET `/api/results/{nombre}`

Devuelve el JSON completo de ese archivo (la misma forma que un elemento de `resultados`).

```bash
curl.exe "https://llmextractorinformaciondoc-production.up.railway.app/api/results/constancia.json"
```

| Código | Cuándo |
| --- | --- |
| 400 | El nombre trae `/`, `\` o empieza con `.` |
| 404 | Ese archivo no existe |
| 500 | El archivo guardado no es JSON válido |

### DELETE `/api/results`

Borra los archivos de resultado del servidor, incluido el reporte.

```bash
curl.exe -X DELETE "https://llmextractorinformaciondoc-production.up.railway.app/api/results"
```

```json
{
  "eliminados": 2,
  "total": 0,
  "archivos": []
}
```

## Qué trae `datos`

Extractor `constancia_situacion_fiscal`. Los textos salen como cadena. Si el dato no aparece en el documento, la cadena va vacía. Las listas van en `[]` si no hay filas.

Obligatorios de negocio. Sin ellos el estado no puede ser `exito`:

| Campo | Formato |
| --- | --- |
| `rfc` | RFC, en mayúsculas |
| `fecha_inicio_operaciones` | `dd/mm/aaaa` |
| `estatus_padron` | `ACTIVO`, `SUSPENDIDO`, `CANCELADO`, `NO LOCALIZADO` u `OTRO` |

Identificación y domicilio (opcionales):

`curp`, `id_cif`, `nombre`, `primer_apellido`, `segundo_apellido`, `denominacion_razon_social`, `regimen_capital`, `nombre_comercial`, `fecha_ultimo_cambio_estado`, `lugar_fecha_emision`, `codigo_postal`, `tipo_vialidad`, `nombre_vialidad`, `numero_exterior`, `numero_interior`, `colonia`, `localidad`, `municipio`, `entidad_federativa`, `entre_calle`, `y_calle`.

Listas:

| Lista | Campos de cada fila |
| --- | --- |
| `actividades_economicas` | `orden`, `actividad`, `porcentaje`, `fecha_inicio`, `fecha_fin` |
| `regimenes` | `regimen`, `fecha_inicio`, `fecha_fin` |
| `obligaciones` | `descripcion`, `descripcion_vencimiento`, `fecha_inicio`, `fecha_fin` |

Ejemplo de un resultado `exito` (recortado):

```json
{
  "archivo": "constancia.pdf",
  "extractor": "constancia_situacion_fiscal",
  "modelo": "llama3.2",
  "ok": true,
  "estado": "exito",
  "datos": {
    "rfc": "GARC850101ABC",
    "fecha_inicio_operaciones": "15/03/2010",
    "estatus_padron": "ACTIVO",
    "nombre": "JUAN CARLOS",
    "primer_apellido": "GARCIA",
    "codigo_postal": "01000",
    "actividades_economicas": [
      {
        "orden": "1",
        "actividad": "Comercio al por menor",
        "porcentaje": "100",
        "fecha_inicio": "15/03/2010",
        "fecha_fin": ""
      }
    ],
    "regimenes": [],
    "obligaciones": []
  },
  "errores_validacion": [],
  "error": null
}
```

Si el estado es `parcial`, `errores_validacion` explica qué falló:

```json
"errores_validacion": [
  {
    "campo": "rfc",
    "valor": "",
    "motivo": "Campo obligatorio 'rfc' vacío"
  }
]
```
