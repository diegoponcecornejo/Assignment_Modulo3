"""Herramientas de orientación sobre objetos perdidos de ISUR Atiende.

El agente consulta el procedimiento para orientar a los alumnos sobre
cómo avisar de un hallazgo, reportar una pérdida y solicitar la
recuperación de un objeto.

La herramienta solo lee el documento. Los avisos, reportes y actuaciones
de las asesoras se registran mediante las rutas de la API.
"""

from pathlib import Path

from langchain_core.tools import tool

# El procedimiento está en la misma carpeta que este archivo.
# La ruta se resuelve desde tools.py para que la lectura funcione
# aunque el proceso se inicie desde otra carpeta.
FUENTE_PROCEDIMIENTO = Path(__file__).with_name("procedimiento.md")


@tool
def consultar_procedimiento() -> str:
    """Lee el procedimiento de objetos perdidos de ISUR Atiende.

    Usa esta herramienta antes de responder preguntas sobre avisos de
    hallazgo, recepción física, reportes de pérdida, seguimiento,
    verificación, retiro, custodia o descarte.

    Devuelve el contenido de procedimiento.md. Si la respuesta se basa
    en el documento, cita [procedimiento.md]. Si el dato solicitado no
    aparece, indica que el alumno debe consultar con una asesora.
    """
    # Si falla la lectura, dejamos que el error llegue a las barandas
    # del agente. La v2 puede reintentar ante un OSError.
    return FUENTE_PROCEDIMIENTO.read_text(encoding="utf-8")