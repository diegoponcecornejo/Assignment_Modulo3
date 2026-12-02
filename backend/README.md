# Backend - el asistente en producción

El agente del curso (v1 y v2) y su API con FastAPI. Es la carpeta que se
despliega en **Render**. Acá viven las claves, la memoria y los pasos de la
práctica. Los pasos para desplegar están en el `README.md` de
`practica-clase-04`.

```
backend/
├── asistente/                 el agente (estructura de LangGraph)
│   ├── agent.py               v1, v2 (con BARANDAS) y armar_agente()
│   └── utils/
│       ├── tools.py           buscar_fecha, contar_dias, buscar_en_documentos
│       └── documentos.py      la base vectorial, guardada en documentos.db
├── api/                       la API (FastAPI)
│   ├── main.py                GET /salud, POST /preguntar, POST /feedback
│   └── esquemas.py            qué entra y qué sale (Pydantic)
├── documentos/                lo que consulta el RAG
├── evaluadores.py             los cuatro criterios de la clase 3
├── paso0 a paso4              diagnóstico y optimización continua
├── langgraph.json             las dos versiones, también para el Agent Server
├── .python-version            Python 3.12, en tu computadora y en Render
└── pyproject.toml, uv.lock, .env.example
```

---

## 1. Cómo arrancar (en tu computadora)

```bash
uv sync
cp .env.example .env      # en Windows: Copy-Item .env.example .env
uv run paso0_verificar_entorno.py
uv run fastapi dev api/main.py
```

En http://127.0.0.1:8000/docs está la documentación interactiva.

---

## 2. Lo nuevo de la API: tres variables de entorno

La API es la de la clase 3. Lo que cambia entre tu computadora y Render no es el
código: son las variables de entorno.

| Variable | En tu computadora (`.env`) | En Render (Environment) | Para qué |
|---|---|---|---|
| `LANGSMITH_AGENT_ENVIRONMENT` | `local` | `production` | Separar tus pruebas del uso real |
| `VERSION_AGENTE` | `v1` (o `v2` para probar) | `v1`, y `v2` cuando gane | Qué versión atiende |
| `CLAVE_API` | vacía (API abierta) | una clave larga | Que nadie más use tu API |

Con `CLAVE_API` cargada, `/preguntar` y `/feedback` piden el encabezado
`X-API-Key`. En `/docs` no lo vas a poder probar sin él: eso es lo que queremos.
`/salud` queda abierta (Render la usa para saber si la API está viva) y dice
qué versión está atendiendo.

---

## 3. Los endpoints

| Endpoint | Recibe | Devuelve |
|---|---|---|
| `GET /salud` | nada | `{"estado": "ok", "modelo": ..., "version": ...}` |
| `POST /preguntar` | `pregunta`, `hilo_id`, `alumno` (+ `X-API-Key`) | `respuesta`, `hilo_id`, `run_id`, `herramientas` |
| `POST /feedback` | `run_id`, `le_sirvio`, `comentario` (+ `X-API-Key`) | `{"guardado": true}` |

Cada traza `consulta-web` lleva como metadatos el alumno, el canal y la
**versión** del agente.

---

## 4. Los pasos de la práctica

| Script | Qué hace |
|---|---|
| `paso1_metricas_de_produccion.py` | El tablero del entorno production: volumen, errores, latencia, costo, calidad y herramientas |
| `paso2_comparar_versiones.py` | La v1 y la v2 rinden el mismo examen |
| `paso3_barandas.py` | Las barandas de la v2, una por una |
| `paso4_de_produccion_al_dataset.py` | Las consultas con pulgar abajo, a un dataset para revisar |

Los pasos usan el agente de `asistente/agent.py` directamente, sin pasar por
la API. Se corren en tu computadora, con tu `.env`.

---

## 5. También como Agent Server

```bash
uv run langgraph dev
```

En Studio podés elegir `asistente` (v1) o `asistente_v2`.

---

## 6. ¿Y si algo falla?

| Lo que ves | Qué significa | Qué hacer |
|---|---|---|
| `ModuleNotFoundError: No module named 'asistente'` | No estás parado en `backend/` | `cd backend` |
| `401 Falta la clave de la API` | `CLAVE_API` tiene valor y el pedido no trae la clave | Mandá `X-API-Key`, o dejá `CLAVE_API` vacía en tu `.env` |
| `Address already in use` | Otro programa usa el puerto 8000 | `uv run fastapi dev api/main.py --port 8001` |
| `500 Internal Server Error` | Falló algo adentro (el modelo, LangSmith) | Mirá la terminal de la API (en Render: **Logs**) |
| `no such module: vec0` o `enable_load_extension` | Tu Python no carga extensiones de SQLite | `uv python install 3.12` y `uv sync` |
| `404` del modelo de respaldo | No está disponible para tu cuenta | Cambiá `MODELO_RESPALDO` en `asistente/agent.py` |
| `Unable to configure formatter 'simple'` (Windows) | Falta `colorama` | `uv sync` con la carpeta actualizada |



# Backend de ISUR Atiende

El backend combina un agente de orientación sobre objetos perdidos con una API FastAPI que registra hallazgos, pérdidas y actuaciones de las asesoras. El agente consulta el procedimiento de ISUR Atiende. SQLite conserva los registros operativos y LangSmith reúne las trazas y evaluaciones del piloto.

Esta carpeta se despliega en Render. Para conocer la configuración del frontend y del despliegue, consulta el [README principal del proyecto](../README.md).

```text
backend/
├── api/
│   ├── main.py                       Rutas de FastAPI y permisos por rol
│   └── esquemas.py                   Modelos de entrada y salida con Pydantic
├── asistente/
│   ├── agent.py                      Versiones v1 y v2, barandas y responder()
│   ├── studio.py                     Agente v1 para LangGraph Studio
│   └── utils/
│       ├── tools.py                  Herramienta consultar_procedimiento
│       ├── procedimiento.md           Fuente que consulta el agente
│       └── registros.py               Persistencia y transiciones en SQLite
├── evaluadores.py                    Criterios de evaluación del agente
├── paso0_verificar_entorno.py          Diagnóstico del backend
├── paso1_crear_dataset.py             Creación del dataset de evaluación
├── paso1_metricas_de_produccion.py    Tablero de consultas trazadas
├── paso2_comparar_versiones.py        Comparación de la v1 y la v2
├── paso3_barandas.py                  Pruebas locales de las barandas
├── paso4_de_produccion_al_dataset.py  Selección de casos para revisión
├── langgraph.json                    Configuración de LangGraph Studio
├── .python-version                   Versión de Python del proyecto
├── .env.example                      Plantilla de variables de entorno
├── pyproject.toml                    Dependencias del backend
└── uv.lock                           Versiones resueltas por uv
```

## 1. Arranque local

Desde `backend/`, instala las dependencias con `uv sync`. Si aún no tienes un archivo `.env`, créalo a partir de la plantilla.

En PowerShell:

```powershell
uv sync
Copy-Item .env.example .env
```

En Bash:

```bash
uv sync
cp .env.example .env
```

Completa la configuración en `.env` y luego ejecuta:

```bash
uv run paso0_verificar_entorno.py
uv run fastapi dev api/main.py
```

La documentación interactiva está en [http://127.0.0.1:8000/docs](http://127.0.0.1:8000/docs). Puedes comprobar el estado del servicio en [http://127.0.0.1:8000/salud](http://127.0.0.1:8000/salud).

## 2. Variables de entorno y despliegue

En local, configura las variables en `.env`. En Render, ingrésalas en **Environment**.

| Variable | Valor o uso |
|---|---|
| `CLAVE_API` | Clave compartida entre el backend y Streamlit. Debe estar configurada para iniciar la API. |
| `USUARIOS_JSON` | Objeto JSON que asigna un rol a cada token individual. Los roles del piloto son `reclamante` y `asesora`. |
| `SQLITE_PATH` | Ruta del archivo de datos. Por defecto, `registros.db`. Para un disco persistente montado en `/var/data`, usa `/var/data/registros.db`. |
| `VERSION_AGENTE` | `v1` para la versión base o `v2` para la candidata. |
| `MODELO` | Modelo principal en formato `proveedor:modelo`. |
| `MODELO_RESPALDO` | Modelo alternativo de la v2. Déjalo vacío para desactivar el respaldo. |
| `GOOGLE_API_KEY` | Credencial para los modelos de Google. Si cambias de proveedor, configura sus credenciales y dependencias. |
| `LANGSMITH_API_KEY` | Credencial para las trazas, el feedback, los datasets y los experimentos. |
| `LANGSMITH_PROJECT` | Usa `isur-atiende-local` en tu computadora e `isur-atiende-production` en Render, o los nombres que hayas configurado. |
| `LANGSMITH_TRACING` | Usa `true` para habilitar el trazado. En la API, la consulta también debe estar marcada como demostración. |

En Render, selecciona `backend` como directorio raíz del servicio y configura estos comandos:

```bash
# Compilación
uv sync --no-dev

# Inicio
uv run --no-sync fastapi run api/main.py --host 0.0.0.0 --port $PORT
```

Configura `/salud` como ruta de comprobación del servicio. Para conservar los registros SQLite entre reinicios y despliegues, `SQLITE_PATH` debe apuntar a un disco persistente. Si el servicio usa almacenamiento efímero, trabaja con registros ficticios que puedas volver a crear.

## 3. Rutas de la API

Todas las rutas, salvo `/salud`, requieren el encabezado `X-API-Key`. Las rutas que identifican al usuario también requieren `X-User-Token`.

| Método y ruta | Entrada | Resultado |
|---|---|---|
| `GET /salud` | Sin cuerpo ni clave | Estado del servicio, modelo y versión activa. |
| `POST /preguntar` | `pregunta` y, opcionalmente, `hilo_id` | Respuesta de orientación, herramientas usadas y `run_id` cuando se activa el trazado de la consulta. |
| `POST /feedback/{run_id}` | `le_sirvio` y, opcionalmente, `comentario` | Guarda la valoración asociada a la traza de LangSmith. |
| `POST /hallazgos` | `descripcion`, `lugar` y `fecha_referencial` | Registra el aviso como `pendiente_recepcion` y devuelve su identificador. |
| `POST /perdidas` | `descripcion`, `fecha_referencial` y, opcionalmente, `lugar`. Requiere `X-User-Token`. | Abre el reporte y devuelve su número de seguimiento, aunque todavía no exista un hallazgo asociado. |
| `GET /registros` | `X-User-Token` | Devuelve los registros del reclamante o los registros operativos disponibles para la asesora, según el rol. |
| `GET /corte` | `periodo` y `fecha` como parámetros de consulta. Requiere el token de una asesora. | Muestra los objetos y las solicitudes que corresponde revisar al corte. |
| `POST /registros/{registro}/acciones` | `accion`, `motivo` y los datos que requiera la actuación. Requiere el token de una asesora. | Registra la actuación y devuelve el estado resultante. |

El chat orienta sobre cómo reportar, entregar o recuperar un objeto. Los formularios de hallazgo y pérdida crean los registros en SQLite. La asesora verifica la propiedad, autoriza el retiro y registra las decisiones sobre entrega, prórroga y descarte.

Las consultas trazadas se identifican como `orientacion-isur` y llevan la versión del agente como metadato. Para recoger evidencias del piloto, usa preguntas ficticias y activa el encabezado `X-Demo-Traces: true`. El `run_id` identifica una traza en LangSmith. Los identificadores de hallazgos y pérdidas corresponden a registros de SQLite. El campo `hilo_id`, cuando se envía, sirve como referencia para el cliente.

## 4. Diagnóstico y evaluación

Ejecuta los scripts desde `backend/`. Cada uno usa las variables que necesita del `.env` o del entorno del sistema.

| Script | Qué hace |
|---|---|
| `paso0_verificar_entorno.py` | Comprueba las dependencias, la configuración, SQLite, el procedimiento y la conexión con los modelos y LangSmith. |
| `paso1_crear_dataset.py` | Crea el dataset de preguntas de orientación para los experimentos. |
| `paso1_metricas_de_produccion.py` | Mide volumen, errores, latencia, tokens, costos registrados, feedback y uso de herramientas en las consultas trazadas. |
| `paso2_comparar_versiones.py` | Evalúa la v1 y la v2 con los mismos ejemplos y criterios. Compara las notas, la cobertura, los errores y la latencia. |
| `paso3_barandas.py` | Comprueba el enmascarado de correos, los reintentos de lectura y el límite de llamadas con un modelo simulado y el trazado desactivado. |
| `paso4_de_produccion_al_dataset.py` | Selecciona consultas con feedback negativo. Con `--guardar`, incorpora casos ficticios al dataset de revisión. |

Los evaluadores verifican el uso de la herramienta, la cita del procedimiento, el manejo de información faltante, los conceptos esperados y la brevedad. Revisa también las respuestas de los casos sobre plazos, información reservada y autorización de retiro antes de decidir si publicas la v2.

Los scripts de evaluación y de barandas invocan el agente directamente. Los de métricas y revisión leen las trazas y el feedback almacenados en LangSmith.

## 5. LangGraph Studio

Si tienes instalada la CLI de LangGraph en el entorno del backend, ejecuta:

```bash
uv run langgraph dev
```

En Studio, selecciona el grafo `isur`, que usa la v1 definida en `asistente/studio.py`. Para comparar la v1 y la v2 con el mismo dataset, ejecuta `paso2_comparar_versiones.py`.

## 6. Solución de problemas

| Lo que ves | Qué revisar |
|---|---|
| `ModuleNotFoundError: No module named 'asistente'` | Ejecuta el comando desde `backend/`. |
| VS Code subraya los imports o aparece `No module named 'langchain'` | Ejecuta `uv sync` desde `backend/`. En Windows, selecciona `backend\.venv\Scripts\python.exe` como intérprete del proyecto en VS Code. |
| La API falla al iniciar por falta de `CLAVE_API` | Configura la clave en el backend y usa el mismo valor en Streamlit. |
| `401` al llamar a una ruta | Revisa `X-API-Key`. Si la ruta identifica al usuario, comprueba también `X-User-Token` y su registro en `USUARIOS_JSON`. |
| `403` en `/corte` o en una actuación | Usa el token de un usuario con el rol `asesora`. |
| `422 Unprocessable Entity` | Revisa los campos que indica la respuesta de FastAPI y compáralos con el esquema de `/docs`. |
| `Address already in use` | Inicia la API con `uv run fastapi dev api/main.py --port 8001` y actualiza `URL_BACKEND` en Streamlit. |
| `500 Internal Server Error` | Revisa la terminal de FastAPI o **Logs** de Render para localizar la operación que falló. |
| SQLite no puede abrir el archivo | Revisa `SQLITE_PATH`, los permisos de escritura y, en Render, la ruta donde está montado el disco. |
| El proveedor devuelve `404` para el modelo de respaldo | Verifica el identificador y la disponibilidad del modelo para tu cuenta. Actualiza `MODELO_RESPALDO` en `.env` o en Render. |
| LangSmith no muestra trazas | Comprueba la clave, `LANGSMITH_PROJECT`, `LANGSMITH_TRACING=true` y el encabezado `X-Demo-Traces: true` en una consulta ficticia. |