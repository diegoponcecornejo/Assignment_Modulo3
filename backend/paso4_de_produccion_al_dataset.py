"""Paso 4: convierte el feedback de producción en casos de evaluación.

Selecciona las consultas de orientación de ISUR Atiende que recibieron
una valoración negativa. Guarda las preguntas de demostración en un
dataset de revisión para que una persona prepare la respuesta esperada
y los criterios que correspondan antes de añadirlas al dataset principal.

    producción -> feedback -> revisión -> dataset -> evaluación

Concepto del sílabo: optimización continua basada en evidencias de
producción (Módulo 3, semana 4).

Cómo se ejecuta desde backend/:
    uv run paso4_de_produccion_al_dataset.py

Para guardar, confirma primero que las consultas trazadas son ficticias:
    uv run paso4_de_produccion_al_dataset.py --guardar

Para revisar pruebas locales o cambiar el periodo:
    uv run paso4_de_produccion_al_dataset.py --proyecto isur-atiende-local --dias 7
"""

import argparse
import asyncio
import os
from datetime import datetime, timedelta, timezone
from pathlib import Path

from dotenv import load_dotenv
from langsmith import Client

from asistente.agent import ocultar_correos

PROYECTO_PRODUCCION = "isur-atiende-production"
NOMBRE_EJECUCION = "orientacion-isur"
DATASET_REVISAR = "isur-atiende-para-revisar"
DIAS = 14
TAMANO_LOTE_FEEDBACK = 100


def leer_argumentos():
    """Selecciona el proyecto, el periodo y si se guardarán los casos."""
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--proyecto", default=PROYECTO_PRODUCCION)
    parser.add_argument("--dias", type=int, default=DIAS)
    parser.add_argument(
        "--guardar",
        action="store_true",
        help="Copia los casos al dataset de revisión. Usa solo trazas ficticias.",
    )
    args = parser.parse_args()
    if args.dias <= 0:
        parser.error("--dias debe ser un número entero positivo.")
    return args


def leer_consultas_negativas(cliente, proyecto, desde, hasta):
    """Selecciona las trazas raíz con al menos un «No me sirvió»."""
    consultas = {
        run.id: run
        for run in cliente.list_runs(
            project_name=proyecto,
            is_root=True,
            start_time=desde,
        )
        if run.name == NOMBRE_EJECUCION and run.start_time <= hasta
    }

    # Preguntamos por las valoraciones de estas trazas en lotes.
    # Si una traza tiene varias valoraciones negativas, se copia una vez.
    ids = list(consultas)
    negativas = set()
    for inicio in range(0, len(ids), TAMANO_LOTE_FEEDBACK):
        for nota in cliente.list_feedback(
            run_ids=ids[inicio:inicio + TAMANO_LOTE_FEEDBACK],
            feedback_key=["le_sirvio"],
        ):
            if nota.score == 0 and nota.run_id in consultas:
                negativas.add(nota.run_id)

    return [run for run_id, run in consultas.items() if run_id in negativas]


def extraer_pregunta(run):
    """Recupera el último mensaje de texto que envió el alumno."""
    mensajes = (run.inputs or {}).get("messages")
    if not isinstance(mensajes, list):
        return None

    for mensaje in reversed(mensajes):
        if not isinstance(mensaje, dict):
            continue

        # LangSmith puede mostrar el mensaje directo o serializado
        # por LangChain con sus datos dentro de kwargs.
        datos = mensaje.get("kwargs")
        if not isinstance(datos, dict):
            datos = mensaje

        rol = datos.get("role") or datos.get("type") or mensaje.get("role")
        identificador = mensaje.get("id")
        es_mensaje_humano = (
            isinstance(identificador, list)
            and identificador[-1:] == ["HumanMessage"]
        )
        if rol not in {"user", "human"} and not es_mensaje_humano:
            continue

        contenido = datos.get("content")
        if isinstance(contenido, str) and contenido.strip():
            return ocultar_correos(contenido.strip())

        # Si el último mensaje del alumno carece de texto, se omite
        # la traza para evitar copiar una pregunta anterior.
        return None

    return None


def preparar_ejemplos(cliente, consultas, existe_dataset, proyecto):
    """Prepara ejemplos sin repetir trazas ya presentes en revisión."""
    copiados = set()
    if existe_dataset:
        copiados = {
            str(ejemplo.metadata["run_id"])
            for ejemplo in cliente.list_examples(dataset_name=DATASET_REVISAR)
            if ejemplo.metadata and ejemplo.metadata.get("run_id")
        }

    ejemplos = []
    repetidos = 0
    sin_pregunta = 0

    for run in consultas:
        run_id = str(run.id)
        if run_id in copiados:
            repetidos += 1
            continue

        pregunta = extraer_pregunta(run)
        if pregunta is None:
            sin_pregunta += 1
            continue

        ejemplos.append(
            {
                "inputs": {"pregunta": pregunta},
                "metadata": {
                    "run_id": run_id,
                    "origen": proyecto,
                    "motivo_revision": "le_sirvio=0",
                },
            }
        )

    return ejemplos, repetidos, sin_pregunta


def revisar_produccion(args):
    """Consulta LangSmith y guarda los ejemplos si se solicitó."""
    cliente = Client(timeout_ms=30_000)
    hasta = datetime.now(timezone.utc)
    desde = hasta - timedelta(days=args.dias)

    consultas = leer_consultas_negativas(cliente, args.proyecto, desde, hasta)
    if not consultas:
        print(f"No hay consultas marcadas como «No me sirvió» en «{args.proyecto}».")
        print("Para la demostración, deja esa valoración en una consulta ficticia trazada.")
        return

    existe_dataset = cliente.has_dataset(dataset_name=DATASET_REVISAR)
    ejemplos, repetidos, sin_pregunta = preparar_ejemplos(
        cliente, consultas, existe_dataset, args.proyecto
    )

    print(f"Proyecto «{args.proyecto}» · últimos {args.dias} días")
    print(f"  Consultas con feedback negativo: {len(consultas)}")
    print(f"  Ya incorporadas a revisión:     {repetidos}")
    print(f"  Sin pregunta de texto legible:  {sin_pregunta}")
    print(f"  Nuevas para revisión:           {len(ejemplos)}")

    if not ejemplos:
        return

    if not args.guardar:
        print("\nVista previa. Agrega --guardar para incorporar los casos ficticios.")
        return

    if not existe_dataset:
        cliente.create_dataset(
            DATASET_REVISAR,
            description="Consultas ficticias de ISUR Atiende con feedback negativo.",
        )

    cliente.create_examples(dataset_name=DATASET_REVISAR, examples=ejemplos)

    print(f"\nSe incorporaron {len(ejemplos)} preguntas a «{DATASET_REVISAR}».")
    print("Revisa cada pregunta y completa su referencia antes de añadirla")
    print("al dataset principal de evaluación.")


async def main():
    """Ejecuta el flujo con el SDK síncrono fuera del bucle de eventos."""
    load_dotenv(Path(__file__).resolve().with_name(".env"))
    args = leer_argumentos()

    if not os.getenv("LANGSMITH_API_KEY", "").strip():
        print("Configura LANGSMITH_API_KEY en el .env del backend.")
        return 1

    try:
        await asyncio.to_thread(revisar_produccion, args)
    except Exception as error:
        print(f"No se pudo completar la revisión en LangSmith ({type(error).__name__}).")
        print("Revisa el proyecto, la clave, el endpoint y los permisos del dataset.")
        return 1

    return 0


if __name__ == "__main__":
    raise SystemExit(asyncio.run(main()))