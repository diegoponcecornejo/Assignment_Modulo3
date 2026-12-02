"""Agente de orientación de ISUR Atiende para objetos perdidos.

Este archivo construye las dos versiones del agente. La v1 es la versión
base y la v2 es la candidata que se compara con ella en las evaluaciones.

La v2 incorpora dos tipos de ajustes:

    1. Instrucciones más precisas para citar el procedimiento, responder
       sobre los plazos y derivar a una asesora cuando falte información.
    2. Barandas adicionales para reintentar la lectura del procedimiento
       y usar un modelo de respaldo si falla el principal.

La API y los scripts de evaluación usan responder(). LangGraph Studio
carga su agente desde asistente/studio.py. Si otro punto de entrada
necesita memoria conversacional, puede pasar un checkpointer a
armar_agente(). El registro operativo de objetos perdidos se maneja
por separado en los módulos de la API y SQLite.

Concepto del sílabo: optimización continua a partir de trazas y
métricas de producción (Módulo 3, semana 4).
"""

import os
import re
from functools import lru_cache
from uuid import UUID

from dotenv import load_dotenv
from langchain.agents import create_agent
from langchain.agents.middleware import (
    ModelCallLimitMiddleware,
    ModelFallbackMiddleware,
    PIIMiddleware,
    ToolRetryMiddleware,
)

from asistente.utils.tools import consultar_procedimiento

load_dotenv()

# Configura los modelos en .env con el formato proveedor:modelo.
# El respaldo predeterminado es otro modelo de Google. Para cubrir una
# caída de todo el proveedor, configura un modelo de otro proveedor.
MODELO = os.getenv("MODELO", "google_genai:gemini-2.5-flash")
MODELO_RESPALDO = os.getenv(
    "MODELO_RESPALDO",
    "google_genai:gemini-2.5-flash-lite",
).strip()

CORREO = re.compile(
    r"[A-Z0-9.!#$%&'*+/=?^_`{|}~-]+@[A-Z0-9-]+(?:\.[A-Z0-9-]+)+",
    re.IGNORECASE,
)


# Versión 1: instrucciones de base.
INSTRUCCIONES = (
    "Eres el asistente de orientación de ISUR Atiende para objetos perdidos. "
    "Ayuda a los alumnos a saber cómo avisar que encontraron un objeto, "
    "reportar una pérdida y seguir el procedimiento de recuperación. "
    "Antes de responder sobre el trámite, usa consultar_procedimiento. "
    "Si tu respuesta se basa en el documento, cita [procedimiento.md]. "
    "Si falta información para responder, indica que deben consultar "
    "con una asesora de ISUR Atiende. "
    "No confirmes coincidencias, no reveles datos reservados, "
    "no afirmes que registraste un trámite y no autorices retiros. "
    "Responde en español y en un máximo de tres líneas."
)


# Versión 2: conserva las instrucciones de base y precisa los casos ambiguos.
INSTRUCCIONES_V2 = INSTRUCCIONES + (
    "\nIndicaciones adicionales:\n"
    "- Si preguntan por una fecha, distingue la fecha de corte académico "
    "del retiro y del seguimiento, que carecen de plazo propio.\n"
    "- En el corte, la asesora puede prorrogar la custodia de un objeto "
    "con una solicitud en revisión o un retiro autorizado. La decisión "
    "depende del tiempo transcurrido desde la solicitud o la autorización. "
    "No inventes fechas ni un número fijo de días para conceder la prórroga.\n"
    "- Si el documento no contiene el dato, responde: «No encontré esa "
    "información en el procedimiento. Consulta con una asesora de "
    "ISUR Atiende».\n"
    "- Si la consulta es ajena al trámite, indica que está fuera del "
    "alcance de la orientación sobre objetos perdidos."
)


def ocultar_correos(texto: str) -> str:
    """Reemplaza las direcciones de correo que aparecen en el texto."""
    return CORREO.sub("[correo oculto]", texto)


def barandas(version: str, limite: int = 5, *, respaldo: bool = True):
    """Configura las medidas de protección para cada versión."""
    reglas = [
        # Refuerza el enmascarado de correos en la entrada y la salida.
        # responder() también limpia la pregunta antes de iniciar la traza.
        PIIMiddleware(
            "email",
            strategy="redact",
            apply_to_input=True,
            apply_to_output=True,
        ),
        # Limita las llamadas al modelo para controlar el costo y los bucles.
        ModelCallLimitMiddleware(run_limit=limite, exit_behavior="end"),
    ]

    if version == "v2":
        # La herramienta solo lee el procedimiento. Si ocurre un error de
        # lectura, hace hasta dos reintentos. Si persiste, informa al modelo.
        reglas.append(
            ToolRetryMiddleware(
                max_retries=2,
                initial_delay=0.5,
                max_delay=2,
                retry_on=(OSError,),
                on_failure="continue",
            )
        )

        # El respaldo es opcional. El script de pruebas puede desactivarlo.
        if respaldo and MODELO_RESPALDO and MODELO_RESPALDO != MODELO:
            reglas.append(ModelFallbackMiddleware(MODELO_RESPALDO))

    return reglas


def armar_agente(version: str = "v1", checkpointer=None):
    """Construye la versión solicitada, con memoria opcional."""
    if version not in {"v1", "v2"}:
        raise ValueError(f"Versión de agente inválida: {version!r}. Usa v1 o v2.")

    instrucciones = INSTRUCCIONES_V2 if version == "v2" else INSTRUCCIONES

    return create_agent(
        MODELO,
        tools=[consultar_procedimiento],
        system_prompt=instrucciones,
        middleware=barandas(version),
        checkpointer=checkpointer,
    )


@lru_cache(maxsize=2)
def _agente_de_orientacion(version: str):
    """Reutiliza un agente sin memoria por cada versión."""
    return armar_agente(version)


def responder(pregunta: str, version: str, run_id: UUID | None = None) -> dict:
    """Responde una consulta y devuelve el texto y las herramientas usadas."""
    config = {
        "run_name": "orientacion-isur",
        "tags": ["isur", version],
        "metadata": {"version": version},
        "recursion_limit": 12,
    }
    if run_id is not None:
        config["run_id"] = run_id

    resultado = _agente_de_orientacion(version).invoke(
        {"messages": [{"role": "user", "content": ocultar_correos(pregunta)}]},
        config=config,
    )
    mensajes = resultado["messages"]

    herramientas = [
        llamada["name"]
        for mensaje in mensajes
        for llamada in getattr(mensaje, "tool_calls", [])
    ]

    return {
        "respuesta": ocultar_correos(mensajes[-1].text),
        "herramientas": herramientas,
    }