"""Paso 2: compara las versiones v1 y v2 de ISUR Atiende.

Para saber si un cambio en el agente mejora las respuestas, evaluamos
ambas versiones con los mismos ejemplos de orientación sobre objetos
perdidos. Comparamos la calidad por criterio, los errores y la latencia.

Los dos experimentos quedan registrados en LangSmith. Sus resultados
sirven como evidencia para el punto 6 del assignment. La decisión de
publicar la v2 se toma después de revisar los resultados y los casos
en los que alguna versión falló.

Concepto del sílabo: optimización continua a partir de trazas y
métricas de producción (Módulo 3, semana 4).

Cómo se ejecuta desde backend/, con el dataset creado:
    uv run paso2_comparar_versiones.py

Si aprobaste la v2 después de revisar la comparación, configura
VERSION_AGENTE=v2 en Render.
"""

from collections import defaultdict
from pathlib import Path
from statistics import mean

from dotenv import load_dotenv
from langsmith import Client

from asistente.agent import MODELO, MODELO_RESPALDO
from evaluadores import CRITERIOS, responder
from paso1_crear_dataset import DATASET


def responder_v1(inputs: dict) -> dict:
    """Responde un ejemplo del dataset con la versión base."""
    return responder(inputs, version="v1")


def responder_v2(inputs: dict) -> dict:
    """Responde el mismo ejemplo del dataset con la versión candidata."""
    return responder(inputs, version="v2")


def evaluar_version(cliente, ejemplos, version, objetivo, etiqueta):
    """Ejecuta y registra un experimento para la versión seleccionada."""
    print(f"Evaluando la {version} con {len(ejemplos)} ejemplos...")

    metadata = {
        "aplicacion": "isur-atiende",
        "dataset": DATASET,
        "modelo": MODELO,
        "version": version,
    }
    if version == "v2" and MODELO_RESPALDO and MODELO_RESPALDO != MODELO:
        metadata["modelo_respaldo"] = MODELO_RESPALDO

    return cliente.evaluate(
        objetivo,
        data=ejemplos,
        evaluators=CRITERIOS,
        experiment_prefix=f"isur-{version}-{etiqueta}",
        metadata=metadata,
        max_concurrency=2,
        blocking=True,
    )


def resumir(resultados):
    """Reúne las notas, los errores y las latencias de un experimento."""
    notas = defaultdict(list)
    latencias = []
    total = 0
    errores = 0

    for fila in resultados:
        total += 1
        run = fila["run"]

        if run.error:
            errores += 1
            continue

        if run.latency is not None:
            latencias.append(run.latency)

        for evaluacion in fila["evaluation_results"]["results"]:
            # Una nota de 0 sí cuenta. Una nota ausente queda fuera
            # del promedio y se refleja en la cobertura del criterio.
            if evaluacion.score is not None:
                notas[evaluacion.key].append(float(evaluacion.score))

    return {
        "total": total,
        "errores": errores,
        "notas": notas,
        "latencias": latencias,
    }


def formato_nota(valores, total):
    """Muestra el promedio y cuántas ejecuciones aportaron una nota."""
    if not valores:
        return f"Sin datos (0/{total})"
    return f"{mean(valores):.1%} ({len(valores)}/{total})"


def formato_latencia(resumen):
    """Muestra la latencia media de las ejecuciones exitosas con ese dato."""
    latencias = resumen["latencias"]
    exitosas = resumen["total"] - resumen["errores"]
    if not latencias:
        return f"Sin datos (0/{exitosas})"
    return f"{mean(latencias):.2f} s ({len(latencias)}/{exitosas})"


def mostrar_comparacion(v1, v2):
    """Presenta las métricas de las dos versiones lado a lado."""
    print("\nComparación de versiones")
    print(f"{'Métrica':<30} {'v1':>22} {'v2':>22}")

    criterios = dict.fromkeys(
        [criterio.__name__ for criterio in CRITERIOS]
        + list(v1["notas"])
        + list(v2["notas"])
    )
    for criterio in criterios:
        nota_v1 = formato_nota(v1["notas"].get(criterio, []), v1["total"])
        nota_v2 = formato_nota(v2["notas"].get(criterio, []), v2["total"])
        print(f"{criterio:<30} {nota_v1:>22} {nota_v2:>22}")

    errores_v1 = f"{v1['errores']}/{v1['total']}"
    errores_v2 = f"{v2['errores']}/{v2['total']}"
    print(f"{'Ejecuciones con error':<30} {errores_v1:>22} {errores_v2:>22}")
    print(
        f"{'Latencia media':<30} "
        f"{formato_latencia(v1):>22} {formato_latencia(v2):>22}"
    )


def main():
    """Ejecuta ambos experimentos y muestra los resultados."""
    load_dotenv(Path(__file__).resolve().with_name(".env"))
    cliente = Client()

    if not cliente.has_dataset(dataset_name=DATASET):
        print(f"No se encontró el dataset «{DATASET}».")
        print("Primero ejecuta: uv run paso1_crear_dataset.py")
        return 1

    # Cargamos los ejemplos una sola vez para que ambas versiones
    # evalúen exactamente las mismas preguntas y referencias.
    ejemplos = list(cliente.list_examples(dataset_name=DATASET))
    if not ejemplos:
        print(f"El dataset «{DATASET}» está vacío.")
        return 1

    resultados_v1 = evaluar_version(
        cliente, ejemplos, "v1", responder_v1, "base"
    )
    resultados_v2 = evaluar_version(
        cliente, ejemplos, "v2", responder_v2, "candidata"
    )

    v1 = resumir(resultados_v1)
    v2 = resumir(resultados_v2)
    mostrar_comparacion(v1, v2)

    print("\nExperimentos en LangSmith")
    print(f"  v1: {resultados_v1.experiment_name}")
    print(f"  v2: {resultados_v2.experiment_name}")
    print("Abre la vista de comparación para revisar cada pregunta y su traza.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())