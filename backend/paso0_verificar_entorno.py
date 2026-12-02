"""Paso 0: verifica el entorno del backend de ISUR Atiende.

Comprueba la versión de Python, las dependencias, el archivo .env,
la configuración de la API, SQLite y la lectura del procedimiento.
También prueba el modelo principal, el respaldo configurado y LangSmith.

Concepto del sílabo: optimización continua a partir de trazas y
métricas de producción (Módulo 3, semana 4).

Cómo se ejecuta desde backend/:
    uv run paso0_verificar_entorno.py

El diagnóstico continúa si una comprobación falla. El resumen indica
qué está listo, qué falta y qué pruebas se omitieron. Las claves se
verifican sin imprimir su contenido.
"""

import json
import os
import shutil
import sqlite3
import sys
from contextlib import closing
from importlib import import_module
from importlib.metadata import version
from pathlib import Path

BACKEND = Path(__file__).resolve().parent

# Nombre del paquete instalado y módulo que importa el backend.
LIBRERIAS = (
    ("fastapi", "fastapi"),
    ("langchain", "langchain"),
    ("langchain-core", "langchain_core"),
    ("langgraph", "langgraph"),
    ("langsmith", "langsmith"),
    ("python-dotenv", "dotenv"),
)


def anotar(resumen, estado, comprobacion, detalle=""):
    """Muestra el resultado y lo guarda para el resumen final."""
    linea = f"[{estado}] {comprobacion}"
    if detalle:
        linea += f": {detalle}"
    print(linea)
    resumen.append((estado, linea))


def verificar_python_y_librerias(resumen):
    """Comprueba Python y los imports que usa el proyecto."""
    actual = sys.version_info
    numero = f"{actual.major}.{actual.minor}.{actual.micro}"
    if actual >= (3, 11):
        anotar(resumen, "OK", "Python", numero)
    else:
        anotar(resumen, "FALTA", "Python", f"{numero}. Se requiere 3.11 o posterior.")

    for paquete, modulo in LIBRERIAS:
        try:
            import_module(modulo)
            anotar(resumen, "OK", paquete, version(paquete))
        except Exception as error:
            anotar(
                resumen, "FALTA", paquete,
                f"{type(error).__name__}. Ejecuta uv sync desde backend/.",
            )

    # Importar langchain por sí solo no verifica los imports del agente.
    try:
        from langchain.agents import create_agent
        from langchain.agents.middleware import (
            ModelCallLimitMiddleware,
            ModelFallbackMiddleware,
            PIIMiddleware,
            ToolRetryMiddleware,
        )

        anotar(resumen, "OK", "Imports del agente y sus barandas")
    except ImportError as error:
        anotar(
            resumen, "FALTA", "Imports del agente y sus barandas",
            f"{type(error).__name__}. Verifica el entorno creado por uv sync.",
        )


def cargar_configuracion(resumen):
    """Busca el .env junto al script y conserva las variables del sistema."""
    ruta_env = BACKEND / ".env"
    if ruta_env.is_file():
        try:
            from dotenv import load_dotenv

            load_dotenv(ruta_env)
            anotar(resumen, "OK", "Archivo .env")
        except Exception as error:
            anotar(resumen, "FALTA", "Lectura del archivo .env", type(error).__name__)
    else:
        anotar(
            resumen, "AVISO", "Archivo .env",
            "Se usarán las variables del sistema. En local puedes copiar .env.example.",
        )

    if (BACKEND / "api" / "main.py").is_file():
        anotar(resumen, "OK", "Estructura de backend/")
    else:
        anotar(resumen, "FALTA", "Estructura de backend/", "Falta api/main.py.")

    # Git sirve para publicar el código. La API puede arrancar sin él.
    if shutil.which("git"):
        anotar(resumen, "OK", "Git disponible en PATH")
    else:
        anotar(resumen, "AVISO", "Git", "Se requiere para publicar desde esta PC.")


def verificar_configuracion(resumen):
    """Comprueba las variables de la API y del experimento."""
    if os.getenv("CLAVE_API", "").strip():
        anotar(resumen, "OK", "CLAVE_API configurada")
    else:
        anotar(resumen, "FALTA", "CLAVE_API", "Configúrala para iniciar la API.")

    # Los valores son tokens privados. Solo se comprueba su estructura
    # y se indica qué roles quedaron disponibles para la demostración.
    try:
        usuarios = json.loads(os.getenv("USUARIOS_JSON", "{}"))
        if not isinstance(usuarios, dict) or any(
            not token.strip() or rol not in ("reclamante", "asesora")
            for token, rol in usuarios.items()
        ):
            raise ValueError("Configuración de usuarios inválida")

        roles_faltantes = {"reclamante", "asesora"} - set(usuarios.values())
        if roles_faltantes:
            anotar(
                resumen, "FALTA", "USUARIOS_JSON",
                "Configura tokens de prueba para: " + ", ".join(sorted(roles_faltantes)),
            )
        else:
            anotar(resumen, "OK", "USUARIOS_JSON", "Reclamante y asesora configurados.")
    except (ValueError, TypeError):
        anotar(
            resumen, "FALTA", "USUARIOS_JSON",
            "Usa un objeto JSON con tokens como claves y roles como valores.",
        )

    version_agente = os.getenv("VERSION_AGENTE", "v1")
    if version_agente in {"v1", "v2"}:
        anotar(resumen, "OK", "VERSION_AGENTE", version_agente)
    else:
        anotar(resumen, "FALTA", "VERSION_AGENTE", "Usa v1 o v2.")

    # La API también requiere que la consulta esté marcada como demostración
    # para enviar su traza a LangSmith.
    trazado = os.getenv("LANGSMITH_TRACING", "").lower()
    if trazado == "true":
        anotar(resumen, "OK", "LANGSMITH_TRACING", "Trazado habilitado para demostraciones.")
    elif trazado in {"", "false"}:
        anotar(
            resumen, "AVISO", "LANGSMITH_TRACING",
            "Actívalo con true cuando vayas a recoger evidencias del piloto.",
        )
    else:
        anotar(resumen, "FALTA", "LANGSMITH_TRACING", "Usa true o false.")

    proyecto = os.getenv("LANGSMITH_PROJECT", "").strip()
    if proyecto:
        anotar(resumen, "OK", "LANGSMITH_PROJECT", proyecto)
    else:
        anotar(
            resumen, "AVISO", "LANGSMITH_PROJECT",
            "Configura el proyecto donde reunirás las trazas del piloto.",
        )


def verificar_sqlite_y_procedimiento(resumen):
    """Prueba SQLite en memoria y comprueba la fuente que usa el agente."""
    # La prueba verifica el motor mediante una escritura aislada.
    # La base operativa de hallazgos y pérdidas queda fuera de esta prueba.
    try:
        with closing(sqlite3.connect(":memory:")) as db:
            db.execute("CREATE TABLE prueba (id INTEGER PRIMARY KEY)")
            db.execute("INSERT INTO prueba (id) VALUES (?)", (1,))
            if db.execute("SELECT id FROM prueba").fetchone() != (1,):
                raise RuntimeError("Resultado inesperado de SQLite")
        anotar(resumen, "OK", "SQLite", sqlite3.sqlite_version)
    except (sqlite3.Error, RuntimeError) as error:
        anotar(resumen, "FALTA", "SQLite", type(error).__name__)

    try:
        from asistente.utils.tools import consultar_procedimiento

        documento = consultar_procedimiento.invoke({})
        if not isinstance(documento, str) or not documento.strip():
            raise ValueError("El procedimiento está vacío")

        anotar(resumen, "OK", "Herramienta consultar_procedimiento")
    except Exception as error:
        anotar(
            resumen, "FALTA", "Herramienta consultar_procedimiento",
            f"{type(error).__name__}. Revisa el archivo procedimiento.md.",
        )


def verificar_modelos(resumen):
    """Prueba los modelos con una solicitud sintética y sin generar trazas."""
    try:
        from langchain.chat_models import init_chat_model
        from langsmith import tracing_context

        from asistente.agent import MODELO, MODELO_RESPALDO
    except ImportError as error:
        anotar(resumen, "FALTA", "Carga de los modelos", type(error).__name__)
        return

    modelos = [("Modelo principal", MODELO)]
    if MODELO_RESPALDO and MODELO_RESPALDO != MODELO:
        modelos.append(("Respaldo de la v2", MODELO_RESPALDO))
    else:
        anotar(resumen, "AVISO", "Respaldo de la v2", "No hay un modelo alternativo configurado.")

    for comprobacion, modelo in modelos:
        try:
            with tracing_context(enabled=False):
                respuesta = init_chat_model(modelo).invoke("Responde solo: Hola.")
            if not respuesta.text.strip():
                raise ValueError("El modelo devolvió una respuesta vacía")

            anotar(resumen, "OK", comprobacion, f"{modelo} respondió.")
        except Exception as error:
            # Algunas excepciones del proveedor incluyen detalles de la
            # solicitud. Solo mostramos el tipo de error.
            anotar(
                resumen, "FALTA", comprobacion,
                f"{modelo}. {type(error).__name__}. Revisa el modelo y sus credenciales.",
            )


def verificar_langsmith(resumen):
    """Comprueba el acceso de lectura a LangSmith con el SDK del proyecto."""
    if not os.getenv("LANGSMITH_API_KEY", "").strip():
        anotar(resumen, "FALTA", "LangSmith", "Configura LANGSMITH_API_KEY.")
        return

    try:
        from langsmith import Client

        # Consumir el primer resultado obliga al cliente a hacer la consulta.
        # Una lista vacía también es válida si la cuenta aún no tiene proyectos.
        next(iter(Client(timeout_ms=10_000).list_projects(limit=1)), None)
        anotar(resumen, "OK", "Conexión con LangSmith")
    except Exception as error:
        anotar(
            resumen, "FALTA", "Conexión con LangSmith",
            f"{type(error).__name__}. Revisa la clave, el endpoint y la conexión.",
        )


def main():
    """Ejecuta las comprobaciones y devuelve el estado del diagnóstico."""
    resumen = []
    print("Verificación del backend de ISUR Atiende\n")

    verificar_python_y_librerias(resumen)
    cargar_configuracion(resumen)
    verificar_configuracion(resumen)
    verificar_sqlite_y_procedimiento(resumen)
    verificar_modelos(resumen)
    verificar_langsmith(resumen)

    print("\nResumen")
    for _, linea in resumen:
        print(f"  {linea}")

    if any(estado == "FALTA" for estado, _ in resumen):
        print("\nRevisa las comprobaciones marcadas como FALTA.")
        return 1

    print("\nLas comprobaciones requeridas pasaron.")
    print("Para iniciar la API desde backend/: uv run fastapi dev api/main.py")
    return 0


if __name__ == "__main__":
    sys.exit(main())