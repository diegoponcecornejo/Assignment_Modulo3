"""Paso 1: métricas de producción del asistente ISUR Atiende.

Lee las trazas de orientación de LangSmith y calcula el volumen, la tasa
de error, la latencia, el consumo de tokens, el costo, el feedback y el
uso de herramientas. El tablero corresponde al punto 5 del assignment.

Los avisos de hallazgo y los reportes de pérdida se guardan en SQLite.
Este tablero mide las consultas de orientación trazadas en LangSmith.

Concepto del sílabo: dashboards, costos, errores y desempeño del agente
en contextos de negocio (Módulo 3, semana 4).

Cómo se ejecuta desde backend/:
    uv run paso1_metricas_de_produccion.py

Para cambiar el proyecto o el periodo:
    uv run paso1_metricas_de_produccion.py --proyecto isur-atiende-local --dias 3
    uv run paso1_metricas_de_produccion.py --desde 2026-12-01T09:00:00-05:00
"""

import argparse
import asyncio
import math
import os
from collections import Counter, defaultdict
from datetime import datetime, timedelta, timezone
from decimal import Decimal
from pathlib import Path
from statistics import mean, median

from dotenv import load_dotenv
from langsmith import Client

PROYECTO_PRODUCCION = "isur-atiende-production"
NOMBRE_EJECUCION = "orientacion-isur"
DIAS = 7
TAMANO_LOTE_FEEDBACK = 100

# Son las claves que genera la API para las consultas trazadas.
CRITERIOS_FEEDBACK = ("es_breve", "cita_fuente", "le_sirvio")


def leer_argumentos():
    """Selecciona el proyecto y el inicio del periodo de medición."""
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--proyecto", default=PROYECTO_PRODUCCION)

    periodo = parser.add_mutually_exclusive_group()
    periodo.add_argument("--dias", type=int, default=DIAS)
    periodo.add_argument("--desde", type=datetime.fromisoformat)

    args = parser.parse_args()
    if args.dias <= 0:
        parser.error("--dias debe ser un número entero positivo.")
    if args.desde is not None and args.desde.utcoffset() is None:
        parser.error("--desde debe incluir zona horaria, por ejemplo -05:00.")

    return args


def leer_consultas(proyecto, desde, hasta):
    """Obtiene las consultas de orientación iniciadas durante el periodo."""
    cliente = Client(timeout_ms=30_000)
    return [
        run
        for run in cliente.list_runs(
            project_name=proyecto,
            is_root=True,
            start_time=desde,
        )
        if run.name == NOMBRE_EJECUCION and run.start_time <= hasta
    ]


def leer_feedback(consultas):
    """Agrupa las valoraciones numéricas por criterio."""
    notas = defaultdict(list)
    ids = [run.id for run in consultas]
    if not ids:
        return notas

    cliente = Client(timeout_ms=30_000)

    # Consultamos por lotes para acotar el número de IDs por solicitud.
    for inicio in range(0, len(ids), TAMANO_LOTE_FEEDBACK):
        lote = ids[inicio:inicio + TAMANO_LOTE_FEEDBACK]
        for nota in cliente.list_feedback(
            run_ids=lote,
            feedback_key=CRITERIOS_FEEDBACK,
        ):
            if nota.score is not None:
                notas[nota.key].append(float(nota.score))

    return notas


def contar_herramientas(proyecto, desde, hasta, consultas):
    """Cuenta las llamadas a herramientas de las trazas seleccionadas."""
    cliente = Client(timeout_ms=30_000)
    trazas = {run.trace_id or run.id for run in consultas}

    # El proyecto puede contener otras pruebas. Limitamos el conteo
    # a las herramientas de las consultas incluidas en el tablero.
    return Counter(
        run.name
        for run in cliente.list_runs(
            project_name=proyecto,
            run_type="tool",
            start_time=desde,
        )
        if run.trace_id in trazas and run.start_time <= hasta
    )


def mostrar_latencias(finalizadas):
    """Calcula la mediana y el p95 por rango más próximo."""
    latencias = sorted(
        (run.end_time - run.start_time).total_seconds()
        for run in finalizadas
    )
    if not latencias:
        print("  Latencia p50 y p95       Sin ejecuciones finalizadas")
        return

    posicion_p95 = math.ceil(0.95 * len(latencias)) - 1
    print(f"  Latencia p50            {median(latencias):.2f} s")
    print(f"  Latencia p95            {latencias[posicion_p95]:.2f} s")


def mostrar_consumo(finalizadas):
    """Informa los tokens, el costo registrado y la cobertura de ambos."""
    tokens = [
        run.total_tokens
        for run in finalizadas
        if run.total_tokens is not None
    ]
    costos = [
        run.total_cost
        for run in finalizadas
        if run.total_cost is not None
    ]
    total = len(finalizadas)

    print("\nTOKENS Y COSTO")
    if tokens:
        print(f"  Tokens registrados        {sum(tokens):,}")
        print(f"  Tokens por consulta       {mean(tokens):,.1f}")
        print(f"  Cobertura de tokens       {len(tokens)}/{total} consultas finalizadas")
    else:
        print("  Sin datos de tokens para las consultas del periodo.")

    # Usamos el costo de las trazas raíz. Sumar también los costos de
    # sus ejecuciones hijas podría duplicar el consumo.
    if costos:
        costo_registrado = sum(costos, Decimal("0"))
        costo_por_mil = costo_registrado / len(costos) * 1000
        print(f"  Costo registrado          USD {costo_registrado:.4f}")
        print(f"  Costo por 1000 consultas  USD {costo_por_mil:.2f}")
        print(f"  Cobertura de costo        {len(costos)}/{total} consultas finalizadas")
    else:
        print("  Sin datos de costo para las consultas del periodo.")


async def main():
    """Lee las trazas y presenta el tablero de producción."""
    load_dotenv(Path(__file__).resolve().with_name(".env"))
    args = leer_argumentos()

    if not os.getenv("LANGSMITH_API_KEY", "").strip():
        print("Configura LANGSMITH_API_KEY en el .env del backend.")
        return 1

    hasta = datetime.now(timezone.utc)
    desde = args.desde or hasta - timedelta(days=args.dias)
    if desde >= hasta:
        print("La fecha de inicio debe ser anterior al momento de la consulta.")
        return 1

    try:
        # Primero obtenemos las trazas raíz. Sus IDs sirven para filtrar
        # el feedback y las llamadas a herramientas.
        consultas = await asyncio.to_thread(
            leer_consultas, args.proyecto, desde, hasta
        )
        if not consultas:
            print(f"No hay trazas de {NOMBRE_EJECUCION} en «{args.proyecto}».")
            print("Verifica el proyecto, el periodo y el trazado de la consulta.")
            return 0

        finalizadas = [
            run for run in consultas
            if run.end_time is not None and run.end_time <= hasta
        ]
        errores = sum(bool(run.error) for run in finalizadas)

        # Estas dos lecturas son independientes. Cada una usa su propio
        # cliente de LangSmith y ejecuta el trabajo en un hilo.
        notas, herramientas = await asyncio.gather(
            asyncio.to_thread(leer_feedback, finalizadas),
            asyncio.to_thread(
                contar_herramientas, args.proyecto, desde, hasta, consultas
            ),
        )
    except Exception as error:
        print(f"No se pudieron leer las métricas de LangSmith ({type(error).__name__}).")
        print("Revisa el proyecto, la clave, el endpoint y la conexión.")
        return 1

    print(f"ISUR Atiende · Proyecto «{args.proyecto}»")
    print(f"Periodo UTC: {desde.astimezone(timezone.utc):%Y-%m-%d %H:%M:%S}")
    print(f"      hasta: {hasta:%Y-%m-%d %H:%M:%S}")

    print("\nDESEMPEÑO")
    print(f"  Consultas trazadas      {len(consultas)}")
    print(f"  Consultas finalizadas   {len(finalizadas)}")
    print(f"  Sin finalizar al corte  {len(consultas) - len(finalizadas)}")
    mostrar_latencias(finalizadas)

    print("\nERRORES")
    if finalizadas:
        tasa_error = errores / len(finalizadas)
        print(f"  Consultas con error    {errores}/{len(finalizadas)} ({tasa_error:.1%})")
    else:
        print("  Sin consultas finalizadas para calcular la tasa de error.")

    mostrar_consumo(finalizadas)

    print("\nCALIDAD · FEEDBACK")
    if not notas:
        print("  Sin valoraciones registradas para las consultas del periodo.")
    for clave, valores in sorted(notas.items()):
        print(f"  {clave:<24} {mean(valores):.1%}  ({len(valores)} valoraciones)")

    print("\nHERRAMIENTAS")
    if not herramientas:
        print("  Sin llamadas a herramientas registradas.")
    for nombre, cantidad in herramientas.most_common():
        print(f"  {nombre:<24} {cantidad}")

    return 0


if __name__ == "__main__":
    raise SystemExit(asyncio.run(main()))