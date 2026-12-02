"""Paso 3: comprueba las barandas del agente de ISUR Atiende.

Un agente debe proteger la información del alumno y responder de forma
controlada cuando una herramienta falla o se alcanza un límite. Este
script comprueba tres barandas:

    1. Datos personales: el correo ficticio se oculta antes de invocar
       el agente y se comprueba qué texto recibió el modelo.
    2. Reintentos: se simula un error al leer el procedimiento. Se
       comprueba tanto la recuperación como el agotamiento de intentos.
    3. Límite de llamadas: se fuerza un máximo de una llamada al modelo
       para comprobar que el agente termina con un aviso.

Las pruebas usan un modelo simulado y datos ficticios. Se ejecutan sin
claves de proveedores y con el trazado de LangSmith desactivado.

Concepto del sílabo: optimización continua y análisis de patrones de
falla (Módulo 3, semana 4).

Cómo se ejecuta desde backend/:
    uv run paso3_barandas.py
"""

from langchain.agents import create_agent
from langchain_core.language_models.fake_chat_models import GenericFakeChatModel
from langchain_core.messages import AIMessage, ToolMessage
from langchain_core.tools import tool
from langsmith import tracing_context
from pydantic import Field

from asistente.agent import barandas, ocultar_correos
from asistente.utils.tools import consultar_procedimiento

PREGUNTA_RETIRO = "¿Quién puede autorizar el retiro de un objeto perdido?"


class ModeloSimulado(GenericFakeChatModel):
    """Devuelve respuestas programadas y registra qué recibió en cada llamada."""

    entradas: list[list[str]] = Field(default_factory=list)

    def bind_tools(self, tools, **kwargs):
        """Permite que el agente use las llamadas a herramientas simuladas."""
        return self

    def _generate(self, messages, *args, **kwargs):
        """Conserva el texto recibido antes de devolver la respuesta prevista."""
        self.entradas.append([mensaje.text for mensaje in messages])
        return super()._generate(messages, *args, **kwargs)


def invocar(agente, pregunta):
    """Ejecuta el agente con la misma limpieza de entrada que usa responder()."""
    resultado = agente.invoke(
        {"messages": [{"role": "user", "content": ocultar_correos(pregunta)}]},
        config={"recursion_limit": 20},
    )
    return resultado["messages"]


def llamada_herramienta(nombre):
    """Simula la decisión del modelo de consultar el procedimiento."""
    return AIMessage(
        content="",
        tool_calls=[{"name": nombre, "args": {}, "id": "lectura-procedimiento"}],
    )


def comprobar(condicion, mensaje):
    """Detiene la prueba con un mensaje claro cuando una baranda falla."""
    if not condicion:
        raise AssertionError(mensaje)


# Baranda 1: protección de datos personales.
def probar_datos_personales():
    correo = "alumna@example.test"
    pregunta = f"Mi correo es {correo}. {PREGUNTA_RETIRO}"

    modelo = ModeloSimulado(
        messages=iter([AIMessage(content="La asesora autoriza el retiro.")])
    )
    agente = create_agent(
        modelo,
        tools=[consultar_procedimiento],
        middleware=barandas("v2", respaldo=False),
    )
    invocar(agente, pregunta)

    comprobar(len(modelo.entradas) == 1, "Se esperaba una llamada al modelo.")
    entrada = "\n".join(modelo.entradas[0])

    comprobar(correo not in entrada, "El correo llegó al modelo.")
    comprobar("[correo oculto]" in entrada, "Falta el marcador de enmascarado.")

    print("1. Datos personales")
    print(f"   Texto recibido por el modelo: {entrada}")


# Baranda 2: manejo de errores de lectura.
def probar_reintentos(*, fallo_persistente):
    intentos = 0

    @tool
    def leer_procedimiento_simulado() -> str:
        """Simula una lectura del procedimiento de objetos perdidos."""
        nonlocal intentos
        intentos += 1

        if fallo_persistente or intentos == 1:
            raise OSError("Error simulado al leer el procedimiento.")

        return "La asesora autoriza el retiro."

    # La salida del modelo está programada. Lo que verificamos es cuántas
    # veces se ejecutó la herramienta y qué resultado recibió el agente.
    texto_final = (
        "No pude consultar el procedimiento. Consulta con una asesora de ISUR Atiende."
        if fallo_persistente
        else "La asesora autoriza el retiro."
    )
    modelo = ModeloSimulado(
        messages=iter([
            llamada_herramienta(leer_procedimiento_simulado.name),
            AIMessage(content=texto_final),
        ])
    )
    agente = create_agent(
        modelo,
        tools=[leer_procedimiento_simulado],
        middleware=barandas("v2", respaldo=False),
    )
    mensajes = invocar(agente, PREGUNTA_RETIRO)
    lecturas = [mensaje for mensaje in mensajes if isinstance(mensaje, ToolMessage)]

    intentos_esperados = 3 if fallo_persistente else 2
    estado_esperado = "error" if fallo_persistente else "success"

    comprobar(intentos == intentos_esperados, f"Se esperaban {intentos_esperados} intentos.")
    comprobar(
        len(lecturas) == 1 and lecturas[0].status == estado_esperado,
        f"La herramienta debía devolver un resultado con estado {estado_esperado}.",
    )
    comprobar(len(modelo.entradas) == 2, "El agente debía continuar después de la lectura.")
    comprobar(mensajes[-1].text == texto_final, "Falta la respuesta final de la prueba.")

    caso = "fallo persistente" if fallo_persistente else "fallo temporal"
    print(f"   {caso}: {intentos} intentos, resultado {estado_esperado}")
    print(f"   {mensajes[-1].text}")


# Baranda 3: límite de llamadas al modelo.
def probar_limite_de_llamadas():
    # Programamos una llamada a una herramienta para que el agente
    # necesite una segunda llamada al modelo. El límite debe impedirla.
    modelo = ModeloSimulado(
        messages=iter([llamada_herramienta(consultar_procedimiento.name)])
    )
    agente = create_agent(
        modelo,
        tools=[consultar_procedimiento],
        middleware=barandas("v2", limite=1, respaldo=False),
    )
    mensajes = invocar(agente, PREGUNTA_RETIRO)
    ultimo = mensajes[-1]

    comprobar(len(modelo.entradas) == 1, "El agente superó el límite de una llamada.")
    comprobar(
        isinstance(ultimo, AIMessage) and bool(ultimo.text.strip()) and not ultimo.tool_calls,
        "El agente debía terminar con un aviso de texto.",
    )

    print("3. Límite de llamadas al modelo")
    print(f"   Llamadas realizadas: {len(modelo.entradas)}")
    print(f"   Aviso: {ultimo.text}")


def main():
    """Ejecuta las pruebas y muestra qué barandas pasaron."""
    with tracing_context(enabled=False):
        probar_datos_personales()

        print("\n2. Reintentos de lectura del procedimiento")
        probar_reintentos(fallo_persistente=False)
        probar_reintentos(fallo_persistente=True)

        print()
        probar_limite_de_llamadas()

    print("\nLas tres barandas superaron las pruebas locales.")


if __name__ == "__main__":
    main()