import logging

import streamlit as st
from langchain_core.exceptions import OutputParserException
from langchain_core.messages import AIMessage, BaseMessage, HumanMessage
from langchain_google_genai import ChatGoogleGenerativeAI
from pydantic import ValidationError

from cadenas import generar_documento_tecnico, generar_prd, responder_conversacion
from config import (
    MODELOS,
    PRD_PATH,
    SEARCH_K,
    TECH_DOCS_PATH,
    TEMPERATURE,
    obtener_api_key,
)
from exportadores import (
    ErrorGuardado,
    documento_tecnico_a_markdown,
    guardar_markdown,
    historias_a_csv,
    prd_a_markdown,
)
from rag import recuperar_documentos

logger = logging.getLogger(__name__)

st.set_page_config(page_title="101_SpecLab", page_icon="🧭", layout="wide")
st.title("SpecLab")
st.caption("Asistente para definir productos de software")


def iniciar_estado(*, reiniciar: bool = False) -> None:
    """Inicializa la información que vive solo durante esta sesión de Streamlit."""
    valores = {
        "mensajes": [
            {
                "rol": "assistant",
                "contenido": "Soy SpecLab, tu asistente para definir productos de software. Cuéntame qué aplicación quieres crear.",
                "fase": "producto",
            }
        ],
        "fase": "producto",
        "preferencias_tecnicas": [],
        "prd": None,
        "prd_markdown": None,
        "documento_tecnico": None,
        "documento_tecnico_markdown": None,
        "historias_csv": None,
        "fuentes_recuperadas": [],
        "documento_tecnico_pendiente": False,
        "prd_pendiente": False,
        "error": None,
        "mensaje_exito": None,
    }
    if reiniciar:
        st.session_state.update(valores)
    else:
        for clave, valor in valores.items():
            st.session_state.setdefault(clave, valor)


def mensajes_para_modelo(turnos: list[dict[str, str]]) -> list[BaseMessage]:
    return [
        HumanMessage(content=turno["contenido"])
        if turno["rol"] == "user"
        else AIMessage(content=turno["contenido"])
        for turno in turnos
    ]


def explicar_fallo_gemini(error: Exception, mensaje: str) -> str:
    causa: BaseException | None = error
    codigo = None
    while causa is not None:
        codigo = getattr(causa, "code", None)
        if isinstance(codigo, int):
            break
        causa = causa.__cause__

    logger.warning("Fallo de Gemini: %s (código: %s)", type(error).__name__, codigo)
    if codigo in (401, 403):
        return "Gemini rechazó el acceso. Revisa la clave de Google y los permisos del proyecto."
    if codigo == 404:
        return (
            "El modelo seleccionado no está disponible. Prueba otro en Configuración."
        )
    if codigo == 429:
        return (
            "Gemini alcanzó el límite de cuota. Espera un poco y vuelve a intentarlo."
            " [Consultar cuota en Google AI Studio](https://aistudio.google.com/rate-limit)."
        )
    if codigo in (500, 502, 503, 504):
        return "Gemini no está disponible temporalmente. Vuelve a intentarlo en este mismo hilo."
    return mensaje


iniciar_estado()

with st.sidebar:
    st.header("Configuración")
    clave_manual = st.text_input(
        "API key de Google",
        type="password",
        help="Si la dejas vacía, se usa GOOGLE_API_KEY del entorno o de .env.",
    )
    modelo = st.selectbox("Modelo", MODELOS)
    documentos_recuperados_k = st.number_input(
        "Documentos técnicos recuperados (K)",
        min_value=1,
        value=SEARCH_K,
        step=1,
        key="documentos_recuperados_k",
    )
    temperatura = st.number_input(
        "Temperatura del modelo",
        min_value=0.0,
        max_value=2.0,
        value=TEMPERATURE,
        step=0.1,
    )
    st.divider()

api_key = clave_manual.strip() or obtener_api_key()
llm = None
if api_key:
    llm = ChatGoogleGenerativeAI(
        model=modelo,
        google_api_key=api_key,
        temperature=temperatura,
    )

estado = st.session_state
columna_chat, columna_resultados = st.columns([3, 2], gap="large")
with columna_chat:
    st.subheader("Conversación")
    fase = (
        "Definición del producto"
        if estado.fase == "producto"
        else "Preferencias técnicas"
    )
    st.caption(f"Fase actual: {fase}")
    conversacion = st.container()
    entrada = st.chat_input(
        "Describe tu idea o responde a la pregunta…", disabled=llm is None
    )
    if llm is None:
        st.info("Introduce tu API key de Google para comenzar.")

with conversacion:
    for turno in estado.mensajes:
        with st.chat_message(turno["rol"]):
            st.markdown(turno["contenido"])

    if llm is not None and entrada and (mensaje := entrada.strip()):
        turno_usuario = {"rol": "user", "contenido": mensaje, "fase": estado.fase}
        if estado.mensajes[-1] != turno_usuario:
            estado.mensajes.append(turno_usuario)
            if estado.fase == "tecnica":
                estado.preferencias_tecnicas.append(mensaje)
                estado.documento_tecnico_pendiente = (
                    estado.documento_tecnico is not None
                )
            elif estado.prd is not None:
                estado.prd_pendiente = True
            with st.chat_message("user"):
                st.markdown(mensaje)
        historial = mensajes_para_modelo(estado.mensajes[:-1])
        estado.error = None

        with (
            st.chat_message("assistant"),
            st.spinner("SpecLab está preparando su respuesta…"),
        ):
            try:
                respuesta = responder_conversacion(mensaje, historial, estado.fase, llm)
            except Exception as error:  # noqa: BLE001 - No mostrar detalles internos del proveedor.
                estado.error = explicar_fallo_gemini(
                    error,
                    "No se pudo obtener una respuesta de Gemini. Puedes seguir en este hilo.",
                )
            else:
                estado.mensajes.append(
                    {"rol": "assistant", "contenido": respuesta, "fase": estado.fase}
                )
                st.markdown(respuesta)

hay_idea = any(
    turno["rol"] == "user" and turno["fase"] == "producto" for turno in estado.mensajes
)
csv_historias = (
    historias_a_csv(estado.prd)
    if estado.prd is not None and estado.prd.historias_usuario
    else None
)
with st.sidebar:
    solicitar_prd = st.button("Generar PRD", disabled=llm is None or not hay_idea)
    solicitar_documento = st.button(
        "Generar documento técnico",
        disabled=llm is None or not estado.prd_markdown or estado.prd_pendiente,
        help="Genera o actualiza primero el PRD. Las preferencias técnicas son opcionales.",
    )
    if estado.prd is not None:
        if estado.fase == "producto":
            st.button(
                "Volver a preferencias técnicas",
                on_click=estado.update,
                args=({"fase": "tecnica"},),
            )
        else:
            st.button(
                "Corregir requisitos del producto",
                on_click=estado.update,
                args=({"fase": "producto"},),
            )
    st.download_button(
        "Generar CSV de historias",
        data=csv_historias or "",
        file_name="historias_usuario.csv",
        mime="text/csv; charset=utf-8",
        on_click="ignore",
        icon=":material/download:",
        disabled=csv_historias is None,
        help="Genera un PRD con historias de usuario para descargarlas como CSV.",
    )
    st.button("Vaciar sesión", on_click=iniciar_estado, kwargs={"reiniciar": True})

if solicitar_prd and llm is not None:
    estado.error = None
    turnos_producto = [
        turno for turno in estado.mensajes if turno["fase"] == "producto"
    ]
    with conversacion, st.spinner("Generando el PRD…"):
        try:
            prd = generar_prd(mensajes_para_modelo(turnos_producto), llm, estado.prd)
            markdown = prd_a_markdown(prd)
            ruta = guardar_markdown(markdown, PRD_PATH, "PRD")
        except ErrorGuardado as error:
            estado.error = str(error)
        except (OutputParserException, ValidationError):
            estado.error = "Gemini devolvió un PRD que no cumple el esquema. Puedes volver a intentarlo."
        except Exception as error:  # noqa: BLE001 - No mostrar detalles internos del proveedor.
            estado.error = explicar_fallo_gemini(
                error, "No se pudo generar el PRD. Puedes volver a intentarlo."
            )
        else:
            confirmacion = (
                "He actualizado el PRD" if estado.prd else "He generado el PRD"
            )
            confirmacion += f" y lo he guardado en `PRD/{ruta.name}`."
            if prd != estado.prd:
                estado.historias_csv = None
                estado.documento_tecnico_pendiente = (
                    estado.documento_tecnico is not None
                )
            estado.prd = prd
            estado.prd_markdown = markdown
            estado.prd_pendiente = False
            estado.fase = "tecnica"
            confirmacion += (
                " Puedes indicar tus preferencias técnicas o pulsar "
                "«Generar documento técnico»."
            )
            estado.mensajes.append(
                {"rol": "assistant", "contenido": confirmacion, "fase": "producto"}
            )
            st.rerun()

if solicitar_documento and llm is not None:
    estado.error = None
    preferencias = "\n".join(estado.preferencias_tecnicas)
    consulta = "\n".join([estado.prd.introduccion, *estado.prd.objetivos, preferencias])
    with conversacion, st.spinner("Generando el documento técnico…"):
        try:
            recuperados = recuperar_documentos(
                consulta, api_key, documentos_recuperados_k
            )
            fuentes = {
                fuente: doc.page_content
                for doc in recuperados
                if (fuente := doc.metadata.get("source")) and doc.page_content.strip()
            }
            if not fuentes:
                raise LookupError
            contexto = "\n\n".join(
                f"Fuente: {fuente}\n{contenido}"
                for fuente, contenido in fuentes.items()
            )
            documento = generar_documento_tecnico(
                estado.prd_markdown,
                preferencias or "No se indicaron preferencias técnicas.",
                contexto,
                llm,
            )
            if any(cita.fuente not in fuentes for cita in documento.fuentes):
                raise OutputParserException(
                    "El documento cita una fuente no recuperada."
                )
            markdown = documento_tecnico_a_markdown(documento)
            ruta = guardar_markdown(markdown, TECH_DOCS_PATH, "documento_tecnico")
        except ErrorGuardado as error:
            estado.error = str(error)
        except LookupError:
            estado.error = (
                "No se encontraron fuentes en el índice técnico. "
                "Ejecuta `python indexador.py` y vuelve a intentarlo."
            )
        except (OutputParserException, ValidationError):
            estado.error = (
                "Gemini devolvió un documento técnico con un formato o fuentes no válidos. "
                "Puedes volver a intentarlo."
            )
        except Exception as error:  # noqa: BLE001 - No mostrar detalles internos del proveedor.
            estado.error = explicar_fallo_gemini(
                error,
                "No se pudo generar el documento técnico. Puedes volver a intentarlo.",
            )
        else:
            estado.documento_tecnico = documento
            estado.documento_tecnico_markdown = markdown
            estado.fuentes_recuperadas = list(fuentes)
            estado.documento_tecnico_pendiente = False
            confirmacion = (
                f"He guardado el documento técnico en `tech_docs/{ruta.name}`. "
                "Puedes descargarlo en Archivos generados."
            )
            estado.mensajes.append(
                {"rol": "assistant", "contenido": confirmacion, "fase": "tecnica"}
            )
            with st.chat_message("assistant"):
                st.markdown(confirmacion)

if estado.error:
    columna_chat.error(estado.error)

with columna_resultados:
    st.subheader("Archivos generados")
    if estado.prd_markdown:
        if estado.prd_pendiente:
            st.caption(
                "Hay mensajes nuevos. Se muestra la última versión válida del PRD."
            )
        with st.expander("PRD.md", expanded=True):
            st.markdown(estado.prd_markdown)
            st.download_button(
                "Descargar PRD",
                data=estado.prd_markdown,
                file_name="PRD.md",
                mime="text/markdown",
                on_click="ignore",
                icon=":material/download:",
            )
            if csv_historias is not None:
                st.download_button(
                    "Descargar historias de usuario (CSV)",
                    data=csv_historias,
                    file_name="historias_usuario.csv",
                    mime="text/csv; charset=utf-8",
                    on_click="ignore",
                    icon=":material/download:",
                )
    else:
        st.caption("Los archivos aparecerán aquí cuando se generen.")
    if estado.documento_tecnico_markdown:
        if estado.documento_tecnico_pendiente or estado.prd_pendiente:
            st.caption(
                "El documento técnico está pendiente de revisión. "
                "Se muestra la última versión válida."
            )
        with st.expander("Documento técnico", expanded=True):
            st.markdown(estado.documento_tecnico_markdown)
            st.download_button(
                "Descargar documento técnico",
                data=estado.documento_tecnico_markdown,
                file_name="documento_tecnico.md",
                mime="text/markdown",
                on_click="ignore",
                icon=":material/download:",
            )
    st.divider()
    st.subheader("Fuentes recuperadas")
    if estado.fuentes_recuperadas:
        st.markdown("\n".join(f"- `{fuente}`" for fuente in estado.fuentes_recuperadas))
    else:
        st.caption("Se mostrarán al generar el documento técnico.")
