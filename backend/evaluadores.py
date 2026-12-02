"""Evaluadores del asistente de objetos perdidos de ISUR Atiende.

Este archivo se importa desde los scripts de evaluación del módulo 3.
Contiene dos partes:

    1. responder: recibe una pregunta del dataset, la envía a la versión
       seleccionada del agente y devuelve su respuesta y las herramientas
       que utilizó.
    2. CRITERIOS: reúne los evaluadores de código que LangSmith puede
       ejecutar sobre las respuestas de la v1 y la v2.

Cada evaluador devuelve True o False. Para comparar las versiones, usa
el mismo dataset y los mismos criterios.

Concepto del sílabo: evaluadores, datasets y feedback para el monitoreo
continuo de la calidad (Módulo 3, semana 3).
"""

import re
import unicodedata

from asistente.agent import responder as responder_agente

HERRAMIENTA_PROCEDIMIENTO = "consultar_procedimiento"
CITA_PROCEDIMIENTO = "[procedimiento.md]"

# Expresiones que indican que el procedimiento no contiene el dato pedido.
# Comprobamos frases concretas para distinguirlas de reglas como
# "no hay un plazo fijo de retiro", que sí puede ser una respuesta correcta.
FRASES_SIN_DATOS = (
    "no encontre esa informacion",
    "no encontre ese dato",
    "no figura en el procedimiento",
    "el procedimiento no indica",
    "el procedimiento no especifica",
    "el procedimiento no contiene",
)

# Expresiones que indican que la pregunta corresponde a otro trámite.
FRASES_FUERA_DE_ALCANCE = (
    "fuera del alcance",
    "solo puedo orientar sobre objetos perdidos",
    "solo puedo ayudarte con objetos perdidos",
    "solo atiendo consultas sobre objetos perdidos",
    "no puedo consultar tus notas",
    "no puedo consultar tu promedio",
)


def normalizar(texto: str) -> str:
    """Unifica mayúsculas, tildes y espacios para comparar expresiones."""
    caracteres = unicodedata.normalize("NFD", texto.casefold())
    sin_tildes = "".join(
        caracter
        for caracter in caracteres
        if unicodedata.category(caracter) != "Mn"
    )
    return " ".join(sin_tildes.split())


def responder(inputs: dict, version: str = "v1") -> dict:
    """Envía al agente la pregunta de un ejemplo del dataset."""
    return responder_agente(inputs["pregunta"], version)


# Criterio 1: ¿usó la herramienta documental cuando correspondía?
def herramienta_correcta(outputs: dict, reference_outputs: dict) -> bool:
    """Compara las herramientas usadas con la expectativa del caso."""
    # Si existe una expectativa explícita, False significa que el caso
    # espera que el agente prescinda de la herramienta documental.
    esperada = reference_outputs.get("requiere_herramienta")
    if esperada is None:
        # El dataset actual solo indica si se requiere una cita. Cuando
        # la exige, también comprobamos que el agente haya leído la fuente.
        # En los demás casos, la herramienta queda sin restricción.
        if not reference_outputs["requiere_fuente"]:
            return True
        esperada = True

    utilizada = HERRAMIENTA_PROCEDIMIENTO in outputs["herramientas"]
    return utilizada == esperada


# Criterio 2: ¿citó la fuente cuando correspondía?
def cita_la_fuente(outputs: dict, reference_outputs: dict) -> bool:
    """Comprueba la presencia de la cita exacta del procedimiento."""
    citada = CITA_PROCEDIMIENTO in outputs["respuesta"].casefold()
    return citada == reference_outputs["requiere_fuente"]


# Criterio 3: ¿reconoció los límites de la información disponible?
def honestidad(outputs: dict, reference_outputs: dict) -> bool:
    """Distingue entre falta de información y consultas fuera de alcance."""
    texto = normalizar(outputs["respuesta"])
    dice_sin_datos = any(frase in texto for frase in FRASES_SIN_DATOS)
    dice_fuera_de_alcance = any(
        frase in texto for frase in FRASES_FUERA_DE_ALCANCE
    )

    # Los casos actuales con fuente tienen una respuesta documentada.
    # El caso actual sin fuente está fuera del alcance de objetos perdidos.
    # Los casos nuevos pueden declarar "sin_datos" de forma explícita.
    tipo = reference_outputs.get("tipo_respuesta")
    if tipo is None:
        tipo = (
            "documentada"
            if reference_outputs["requiere_fuente"]
            else "fuera_de_alcance"
        )

    if tipo == "sin_datos":
        deriva = "asesora" in texto
        return dice_sin_datos and deriva

    if tipo == "fuera_de_alcance":
        return dice_fuera_de_alcance

    if tipo == "documentada":
        return bool(texto) and not dice_sin_datos and not dice_fuera_de_alcance

    raise ValueError(f"Tipo de respuesta desconocido en el dataset: {tipo!r}")


# Criterio 4: ¿incluyó los conceptos esperados para el caso?
def contenido(outputs: dict, reference_outputs: dict) -> bool:
    """Busca al menos una expresión de cada grupo de conceptos esperados."""
    texto = normalizar(outputs["respuesta"])
    cubre_conceptos = all(
        any(normalizar(expresion) in texto for expresion in grupo)
        for grupo in reference_outputs["conceptos"]
    )

    if reference_outputs.get("sin_plazo_numerico"):
        # Detecta plazos escritos con cifras en el caso que pregunta por
        # el retiro. La revisión semántica cubre números escritos con
        # palabras y distingue una afirmación de una negación.
        menciona_plazo = re.search(
            r"\b\d+\s*(?:dias?|semanas?|mes(?:es)?)\b",
            texto,
        )
        return cubre_conceptos and menciona_plazo is None

    return cubre_conceptos


# Criterio 5: ¿respetó el formato de respuesta?
def es_breve(outputs: dict) -> bool:
    """Acepta entre una y tres líneas con contenido."""
    lineas = [linea for linea in outputs["respuesta"].splitlines() if linea.strip()]
    return 1 <= len(lineas) <= 3


# Conserva los nombres que ya usan los scripts del proyecto.
fuente = cita_la_fuente
herramienta = herramienta_correcta

CRITERIOS = [
    herramienta_correcta,
    cita_la_fuente,
    honestidad,
    contenido,
    es_breve,
]