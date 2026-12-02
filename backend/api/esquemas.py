"""Qué entra y qué sale de la API.

Con Pydantic describimos la forma de cada pedido y de cada respuesta.
FastAPI usa estas clases para tres cosas:
    1. Rechazar pedidos mal armados (con un error 422 que explica qué falta).
    2. Convertir el JSON que llega en un objeto de Python.
    3. Armar la documentación de /docs sola.
"""

"""Esquemas de entrada y salida de la API de ISUR Atiende."""

from datetime import date
from typing import Literal

from pydantic import BaseModel, Field


# Chat de orientación y feedback


class Pregunta(BaseModel):
    """Consulta del alumno al agente de orientación."""

    pregunta: str = Field(min_length=1, max_length=1500)
    hilo_id: str | None = Field(
        default=None,
        description="Identificador de la conversación, si el cliente lo utiliza.",
    )


class Respuesta(BaseModel):
    """Respuesta del agente de orientación."""

    respuesta: str
    hilo_id: str | None = Field(
        default=None,
        description="Identificador de la conversación, si el backend lo devuelve.",
    )
    run_id: str | None = Field(
        default=None,
        description="Identificador de la traza de LangSmith, si se generó.",
    )
    herramientas: list[str]


class Opinion(BaseModel):
    """Valoración del alumno sobre una respuesta del agente."""

    le_sirvio: bool
    comentario: str | None = Field(
        default=None,
        max_length=500,
        description="Comentario opcional sobre la respuesta.",
    )


# Avisos de hallazgo y reportes de pérdida


class AvisoHallazgo(BaseModel):
    """Datos que aporta el alumno que encontró un objeto."""

    descripcion: str = Field(min_length=3, max_length=1000)
    lugar: str = Field(
        min_length=2,
        max_length=150,
        description="Lugar donde se encontró el objeto.",
    )
    fecha_referencial: str = Field(
        min_length=3,
        max_length=100,
        description="Fecha exacta o aproximada del hallazgo.",
    )


class ConsultaPerdida(BaseModel):
    """Datos que aporta el alumno sobre el objeto que busca."""

    descripcion: str = Field(min_length=3, max_length=1000)
    lugar: str = Field(
        default="Desconocido",
        min_length=2,
        max_length=150,
        description="Lugar o recorrido probable de la pérdida.",
    )
    fecha_referencial: str = Field(
        min_length=3,
        max_length=100,
        description="Fecha o periodo aproximado de la pérdida.",
    )


class AvisoHallazgoRegistrado(BaseModel):
    """Confirmación de que se registró un aviso de hallazgo."""

    id: int = Field(description="Identificador del aviso en SQLite.")
    tipo: Literal["hallazgo"] = "hallazgo"
    estado: Literal["pendiente_recepcion"] = "pendiente_recepcion"


class ConsultaPerdidaRegistrada(BaseModel):
    """Confirmación de que se abrió un reporte de pérdida."""

    id: int = Field(description="Número de seguimiento del reporte.")
    tipo: Literal["perdida"] = "perdida"
    estado: Literal["abierto"] = "abierto"


class Registro(AvisoHallazgo):
    """Entrada compartida que usan actualmente las rutas operativas."""

    tipo: Literal["hallazgo", "perdida"]
    lugar: str = Field(
        min_length=2,
        max_length=150,
        description="Lugar del hallazgo o lugar probable de la pérdida.",
    )
    fecha_referencial: str = Field(
        min_length=3,
        max_length=100,
        description="Fecha o periodo del hallazgo o de la pérdida.",
    )


# Gestión interna de la asesora


class Accion(BaseModel):
    """Actuación sobre un registro de objetos perdidos."""

    accion: Literal[
        "recibir",
        "vincular",
        "autorizar",
        "entregar",
        "desestimar",
        "prorrogar",
        "descartar",
    ]
    referencia: int | None = None
    periodo: str | None = Field(default=None, max_length=40)
    motivo: str = Field(min_length=3, max_length=1000)
    corte: date | None = None
    revision: date | None = None