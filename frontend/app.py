"""Interfaz web de ISUR Atiende con Streamlit.

El chat consulta al agente de orientación mediante la API de FastAPI.
Los formularios permiten avisar de un hallazgo, reportar una pérdida
y consultar los registros del reclamante. El agente y sus credenciales
de proveedores se configuran en el backend.

Streamlit vuelve a ejecutar este archivo cuando el usuario interactúa
con la página. st.session_state conserva el historial visible del chat
y las confirmaciones de los formularios entre ejecuciones.

Cómo se ejecuta desde frontend/, con el backend activo en otra terminal:
    uv run streamlit run app.py

En Streamlit Community Cloud, configura URL_BACKEND y CLAVE_API en
Secrets. En local, puedes configurarlas en el archivo frontend/.env.
"""

import os
import uuid
from pathlib import Path

import requests
import streamlit as st
from dotenv import load_dotenv
from streamlit.errors import StreamlitSecretNotFoundError

load_dotenv(Path(__file__).resolve().with_name(".env"))

st.set_page_config(page_title="ISUR Atiende · Objetos perdidos")


def configuracion(nombre: str, por_defecto: str = "") -> str:
    """Lee una variable del entorno local o de Secrets de Streamlit."""
    valor = os.getenv(nombre)
    if valor:
        return valor

    try:
        return st.secrets.get(nombre, por_defecto)
    except StreamlitSecretNotFoundError:
        return por_defecto


# En local, usa la dirección de FastAPI. En la nube, usa la URL de Render.
URL_BACKEND = configuracion("URL_BACKEND", "http://127.0.0.1:8000").rstrip("/")
CLAVE_API = configuracion("CLAVE_API")


def llamar_api(
    metodo: str,
    ruta: str,
    *,
    datos: dict | None = None,
    token: str = "",
    trazar_demo: bool = False,
    tiempo_maximo: int = 90,
):
    """Envía una solicitud y devuelve el JSON si la API responde correctamente."""
    encabezados = {"X-API-Key": CLAVE_API}

    if token:
        encabezados["X-User-Token"] = token
    if trazar_demo:
        encabezados["X-Demo-Traces"] = "true"

    try:
        respuesta = requests.request(
            metodo,
            f"{URL_BACKEND}{ruta}",
            headers=encabezados,
            json=datos,
            timeout=tiempo_maximo,
        )
    except requests.Timeout:
        st.error(
            "El servicio demoró en responder. Si estabas registrando un aviso "
            "o una pérdida, verifica si quedó registrado antes de enviarlo otra vez."
        )
        return None
    except requests.RequestException:
        st.error("No se pudo conectar con ISUR Atiende. Inténtalo más tarde.")
        return None

    if respuesta.status_code == 401:
        if token:
            st.error("Revisa tu token personal o la configuración de acceso de la aplicación.")
        else:
            st.error("La API rechazó la clave de aplicación. Revisa la configuración.")
        return None

    if respuesta.status_code == 403:
        st.error("Tu usuario no tiene permiso para realizar esta operación.")
        return None

    if respuesta.status_code == 422:
        st.error(
            "Revisa los campos enviados. El lugar debe tener al menos 2 caracteres "
            "y la descripción y la fecha referencial, al menos 3."
            if ruta in {"/hallazgos", "/perdidas"}
            else "La API rechazó los datos enviados. Revisa el contenido de la solicitud."
        )
        return None

    if not respuesta.ok:
        st.error(f"ISUR Atiende devolvió un error ({respuesta.status_code}).")
        return None

    try:
        return respuesta.json()
    except ValueError:
        st.error("El servicio devolvió una respuesta que la aplicación no pudo leer.")
        return None


def mostrar_chat():
    """Muestra la orientación y permite valorar respuestas trazadas."""
    st.subheader("Orientación sobre objetos perdidos")

    # El trazado del piloto se activa por consulta y solo para demostraciones.
    trazar_demo = st.checkbox(
        "Enviar esta consulta ficticia a LangSmith",
        help="Activa esta opción solo para preguntas de prueba sin datos personales.",
    )

    for indice, mensaje in enumerate(st.session_state.mensajes):
        with st.chat_message(mensaje["rol"]):
            st.write(mensaje["texto"])

            # Cada valoración se asocia a la traza de esa respuesta.
            run_id = mensaje.get("run_id")
            if mensaje["rol"] != "assistant" or not run_id:
                continue

            if mensaje.get("opinion_enviada"):
                st.caption("Valoración registrada.")
                continue

            clave_opinion = f"opinion-{st.session_state.hilo_id}-{indice}"
            with st.form(clave_opinion):
                opinion = st.feedback("thumbs", key=f"{clave_opinion}-pulgar")
                enviar = st.form_submit_button("Enviar valoración")

                if enviar:
                    if opinion is None:
                        st.warning("Selecciona un pulgar antes de enviar.")
                    else:
                        resultado = llamar_api(
                            "POST",
                            f"/feedback/{run_id}",
                            datos={"le_sirvio": opinion == 1},
                        )
                        if resultado and resultado.get("guardado") is True:
                            mensaje["opinion_enviada"] = True
                            st.rerun()

    pregunta = st.chat_input(
        "Pregunta cómo reportar, entregar o recuperar un objeto",
        max_chars=1500,
    )
    if pregunta and pregunta.strip():
        pregunta = pregunta.strip()
        st.session_state.mensajes.append({"rol": "user", "texto": pregunta})

        with st.chat_message("user"):
            st.write(pregunta)

        # La primera consulta puede tardar si el servicio de Render
        # necesita reactivarse antes de atender la solicitud.
        with st.chat_message("assistant"):
            with st.spinner("Consultando el procedimiento de ISUR Atiende..."):
                datos = llamar_api(
                    "POST",
                    "/preguntar",
                    datos={
                        "pregunta": pregunta,
                        "hilo_id": st.session_state.hilo_id,
                    },
                    trazar_demo=trazar_demo,
                    tiempo_maximo=180,
                )

        if datos is not None:
            st.session_state.mensajes.append(
                {
                    "rol": "assistant",
                    "texto": datos["respuesta"],
                    "run_id": datos.get("run_id"),
                }
            )
            # Volvemos a dibujar el chat para mostrar la respuesta
            # y, cuando corresponda, sus botones de valoración.
            st.rerun()


def mostrar_formulario(*, hallazgo: bool, token: str):
    """Envía un aviso de hallazgo o un reporte de pérdida."""
    ruta = "/hallazgos" if hallazgo else "/perdidas"
    titulo = "Avisar de un hallazgo" if hallazgo else "Reportar una pérdida"
    st.subheader(titulo)

    if not hallazgo and not token:
        st.info("Ingresa tu token personal en la barra lateral para registrar la pérdida.")
        return

    if hallazgo:
        st.caption("El aviso queda pendiente hasta que una asesora reciba físicamente el objeto.")
    else:
        st.caption("Puedes registrar la pérdida aunque el objeto todavía no aparezca.")

    with st.form(ruta, clear_on_submit=False):
        descripcion = st.text_area("Descripción del objeto", max_chars=1000)
        lugar = st.text_input(
            "Lugar del hallazgo" if hallazgo else "Lugar o recorrido probable (opcional)",
            max_chars=150,
        )
        fecha = st.text_input(
            "Fecha o periodo aproximado",
            max_chars=100,
            placeholder="Por ejemplo, el martes por la tarde",
        )
        enviar = st.form_submit_button(titulo)

    if enviar:
        # Quitamos espacios antes de validar o enviar los datos.
        descripcion = descripcion.strip()
        lugar = lugar.strip()
        fecha = fecha.strip()

        if len(descripcion) < 3 or len(fecha) < 3:
            st.warning("Escribe al menos 3 caracteres en la descripción y en la fecha o periodo.")
            return
        if (hallazgo or lugar) and len(lugar) < 2:
            st.warning("Escribe al menos 2 caracteres en el lugar.")
            return

        datos = {"descripcion": descripcion, "fecha_referencial": fecha}
        if lugar:
            datos["lugar"] = lugar

        resultado = llamar_api(
            "POST",
            ruta,
            datos=datos,
            token="" if hallazgo else token,
        )
        if resultado is not None:
            if hallazgo:
                st.success(
                    f"Aviso N.º {resultado['id']} registrado. "
                    "El objeto está pendiente de recepción física."
                )
            else:
                st.success(
                    f"Reporte N.º {resultado['id']} abierto. "
                    "Conserva el número para hacer seguimiento."
                )


def mostrar_seguimiento(token: str):
    """Consulta los registros que la API devuelve para el usuario autenticado."""
    st.subheader("Seguimiento de mis registros")

    if not token:
        st.info("Ingresa tu token personal en la barra lateral para consultar tus registros.")
        return

    if st.button("Consultar mis registros"):
        registros = llamar_api("GET", "/registros", token=token)
        if registros is None:
            return
        if not registros:
            st.info("Todavía no tienes registros.")
            return

        # En la vista del alumno mostramos solo los campos de seguimiento.
        filas = [
            {
                "Número": registro["id"],
                "Tipo": registro["tipo"],
                "Estado": registro["estado"].replace("_", " "),
                "Fecha de registro": registro["creado"],
            }
            for registro in registros
        ]
        st.dataframe(filas, hide_index=True)


# Identificador e historial visible de la conversación en esta pestaña.
if "hilo_id" not in st.session_state:
    st.session_state.hilo_id = str(uuid.uuid4())
    st.session_state.mensajes = []

st.title("ISUR Atiende")
st.caption("Objetos perdidos del Instituto del Sur")

if not CLAVE_API:
    st.error("Falta configurar CLAVE_API en frontend/.env o en Secrets de Streamlit.")
    st.stop()

with st.sidebar:
    tramite = st.radio(
        "Selecciona un trámite",
        [
            "Orientación",
            "Avisar de un hallazgo",
            "Reportar una pérdida",
            "Seguimiento",
        ],
    )
    token = st.text_input(
        "Token personal",
        type="password",
        help="Se necesita para reportar una pérdida y consultar tus registros.",
    ).strip()

    if tramite == "Orientación":
        if st.button("Nueva conversación"):
            st.session_state.hilo_id = str(uuid.uuid4())
            st.session_state.mensajes = []
        st.caption(f"Conversación: {st.session_state.hilo_id[:8]}")

if tramite == "Orientación":
    mostrar_chat()
elif tramite == "Avisar de un hallazgo":
    mostrar_formulario(hallazgo=True, token="")
elif tramite == "Reportar una pérdida":
    mostrar_formulario(hallazgo=False, token=token)
else:
    mostrar_seguimiento(token)