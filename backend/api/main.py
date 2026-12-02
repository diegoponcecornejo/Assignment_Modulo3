"""La API del asistente, lista para producción.

Qué hace: publica el agente en tres direcciones (endpoints):

    GET  /salud      ¿la API está viva? (Render la usa para saberlo)
    POST /preguntar  el alumno pregunta, el agente contesta
    POST /feedback   el alumno dice si la respuesta le sirvió

Es la API de la clase 3, con tres cosas nuevas para la nube. Las tres se
configuran con variables de entorno, sin tocar el código:

    - VERSION_AGENTE: qué versión atiende, "v1" o "v2". Publicar la v2 es
      cambiar esta variable en Render.
    - CLAVE_API: si tiene un valor, solo atiende pedidos que traigan esa
      clave en el encabezado X-API-Key. Así nadie más gasta tus tokens.
    - LANGSMITH_AGENT_ENVIRONMENT: "local" en tu computadora y
      "production" en Render. Mismo código, trazas separadas.

Cómo se ejecuta (parado en backend/):
    uv run fastapi dev api/main.py      # en tu computadora
    uv run fastapi run api/main.py      # en la nube
"""

"""API de orientación y gestión de objetos perdidos de ISUR Atiende."""

import hashlib
import json
import logging
import os
import secrets
from contextlib import asynccontextmanager
from datetime import date
from uuid import UUID, uuid4

from fastapi import BackgroundTasks, Depends, FastAPI, Header, HTTPException
from langsmith import Client, tracing_context

from api.esquemas import (
    Accion,
    AvisoHallazgo,
    AvisoHallazgoRegistrado,
    ConsultaPerdida,
    ConsultaPerdidaRegistrada,
    Opinion,
    Pregunta,
    Registro,
    Respuesta,
)
from asistente.agent import MODELO, ocultar_correos, responder
from asistente.utils import registros

logger = logging.getLogger(__name__)


@asynccontextmanager
async def ciclo(_app: FastAPI):
    """Inicializa el registro operativo de SQLite al arrancar la API."""
    if not os.getenv("CLAVE_API"):
        raise RuntimeError("Configura CLAVE_API antes de iniciar la API")

    registros.inicializar()
    yield


app = FastAPI(
    title="ISUR Atiende · Objetos perdidos",
    description="Orientación, avisos de hallazgo y seguimiento de pérdidas.",
    version="2.0.0",
    lifespan=ciclo,
)


# Acceso a la aplicación e identidad del usuario


def verificar_clave(x_api_key: str = Header(default="")):
    clave = os.environ["CLAVE_API"]
    if not secrets.compare_digest(x_api_key.encode(), clave.encode()):
        raise HTTPException(status_code=401, detail="Clave de aplicación inválida")


def usuario(x_user_token: str = Header(default="")) -> tuple[str, str]:
    usuarios = json.loads(os.getenv("USUARIOS_JSON", "{}"))
    rol = usuarios.get(x_user_token) if x_user_token else None

    if rol not in {"reclamante", "asesora"}:
        raise HTTPException(status_code=401, detail="Identificación inválida")

    titular = hashlib.sha256(x_user_token.encode()).hexdigest()[:24]
    return titular, rol


def asesora(persona: tuple[str, str] = Depends(usuario)) -> str:
    titular, rol = persona

    if rol != "asesora":
        raise HTTPException(status_code=403, detail="Acceso reservado a la asesora")

    return titular


# Orientación y feedback


def guardar_evaluacion_online(run_id: UUID, respuesta: str) -> None:
    """Registra dos indicadores simples para una consulta trazada."""
    lineas = [linea for linea in respuesta.splitlines() if linea.strip()]
    indicadores = {
        "es_breve": 1 <= len(lineas) <= 3,
        "cita_fuente": "[procedimiento.md]" in respuesta.lower(),
    }

    try:
        cliente = Client()
        for criterio, resultado in indicadores.items():
            cliente.create_feedback(
                run_id,
                key=criterio,
                score=int(resultado),
                trace_id=run_id,
            )
    except Exception:
        logger.warning("No se pudo registrar la evaluación de la traza %s", run_id)


@app.get("/salud")
def salud():
    return {
        "estado": "ok",
        "modelo": MODELO,
        "version": os.getenv("VERSION_AGENTE", "v1"),
    }


@app.post(
    "/preguntar",
    response_model=Respuesta,
    dependencies=[Depends(verificar_clave)],
)
def preguntar(
    pedido: Pregunta,
    tareas: BackgroundTasks,
    x_demo_traces: bool = Header(default=False),
):
    """Responde una consulta sobre el procedimiento de objetos perdidos."""
    version = os.getenv("VERSION_AGENTE", "v1")
    trazado_activo = os.getenv("LANGSMITH_TRACING", "").lower() == "true"
    trazable = x_demo_traces and trazado_activo
    run_id = uuid4() if trazable else None

    with tracing_context(enabled=trazable):
        resultado = responder(pedido.pregunta, version, run_id)

    if run_id is not None:
        tareas.add_task(guardar_evaluacion_online, run_id, resultado["respuesta"])

    return Respuesta(
        respuesta=resultado["respuesta"],
        hilo_id=pedido.hilo_id,
        run_id=str(run_id) if run_id is not None else None,
        herramientas=resultado["herramientas"],
    )


@app.post("/feedback/{run_id}", dependencies=[Depends(verificar_clave)])
def feedback(run_id: UUID, opinion: Opinion):
    """Guarda la valoración del alumno sobre una respuesta trazada."""
    comentario = ocultar_correos(opinion.comentario) if opinion.comentario else None

    try:
        Client().create_feedback(
            run_id,
            key="le_sirvio",
            score=int(opinion.le_sirvio),
            comment=comentario,
            trace_id=run_id,
        )
    except Exception as error:
        logger.warning("No se pudo guardar la valoración de la traza %s", run_id)
        raise HTTPException(
            status_code=502,
            detail="No se pudo guardar la valoración. Inténtalo nuevamente.",
        ) from error

    return {"guardado": True}


# Avisos, pérdidas y seguimiento


@app.post(
    "/hallazgos",
    response_model=AvisoHallazgoRegistrado,
    status_code=201,
    dependencies=[Depends(verificar_clave)],
)
def hallazgo(datos: AvisoHallazgo):
    """Registra un aviso pendiente de recepción física."""
    registro = Registro(tipo="hallazgo", **datos.model_dump())
    return registros.registrar("consultante", registro)


@app.post(
    "/perdidas",
    response_model=ConsultaPerdidaRegistrada,
    status_code=201,
    dependencies=[Depends(verificar_clave)],
)
def perdida(
    datos: ConsultaPerdida,
    persona: tuple[str, str] = Depends(usuario),
):
    """Abre un reporte de pérdida para el usuario autenticado."""
    titular, _ = persona
    registro = Registro(tipo="perdida", **datos.model_dump())
    return registros.registrar(titular, registro)


@app.get("/registros", dependencies=[Depends(verificar_clave)])
def listar(persona: tuple[str, str] = Depends(usuario)):
    """Devuelve los registros que corresponden al rol autenticado."""
    titular, rol = persona
    return registros.listar(titular, rol == "asesora")


# Gestión interna


@app.get("/corte", dependencies=[Depends(verificar_clave)])
def corte(
    periodo: str,
    fecha: date,
    _responsable: str = Depends(asesora),
):
    """Muestra los objetos y solicitudes que la asesora debe revisar al corte."""
    return registros.revisar_corte(periodo, fecha)


@app.post(
    "/registros/{registro}/acciones",
    dependencies=[Depends(verificar_clave)],
)
def accion(
    registro: int,
    datos: Accion,
    responsable: str = Depends(asesora),
):
    """Registra una actuación autorizada de la asesora."""
    return registros.ejecutar(registro, datos, responsable)