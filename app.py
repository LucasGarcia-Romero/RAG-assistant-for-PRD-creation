import logging

import streamlit as st
from langchain_core.exceptions import OutputParserException
from langchain_core.messages import AIMessage, BaseMessage, HumanMessage
from langchain_google_genai import ChatGoogleGenerativeAI
from pydantic import ValidationError

from admin import VISTA_ADMIN, mostrar_acceso_admin, mostrar_inspector_chroma
from cadenas import (
    generar_documento_tecnico,
    generar_prd,
    responder_conversacion,
    trabajar_historia,
)
from config import (
    DIRECTORIO,
    ENTREGABLES_PATH,
    MODELOS,
    PRD_PATH,
    SEARCH_K,
    TECH_DOCS_PATH,
    TEMPERATURE,
    obtener_api_key,
)
from entregables import (
    ETAPAS_HISTORIA,
    ArchivosHistoria,
    cabecera_entregable,
    datos_historia,
    exportar_entregable,
    guardar_entregables,
    incorporar_entregables,
    metadatos_entregable,
    recuperar_entregables,
)
from exportadores import (
    ErrorGuardado,
    documento_tecnico_a_markdown,
    guardar_markdown,
    historias_a_csv,
    prd_a_markdown,
)
from importadores import (
    extraer_historias,
    huella_del_documento_tecnico,
    huella_markdown,
    leer_markdown,
    tecnicos_asociados,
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
        "historias_disponibles": {},
        "progreso_historias": {},
        "documento_tecnico": None,
        "documento_tecnico_markdown": None,
        "fuentes_recuperadas": [],
        "documento_tecnico_pendiente": False,
        "prd_pendiente": False,
        "error": None,
        "mensaje_exito": None,
    }
    if reiniciar:
        st.session_state.update(valores)
        st.session_state.pop("historia_seleccionada", None)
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


def seleccionar_guardados() -> tuple[str, str | None] | None:
    archivos = sorted(
        (ruta for ruta in PRD_PATH.glob("*.md") if ruta.is_file()), reverse=True
    )
    if not archivos:
        st.caption("No hay archivos Markdown guardados en `PRD/`.")
        return None
    ruta_prd = st.selectbox(
        "PRD guardado", archivos, index=None, format_func=lambda ruta: ruta.name
    )
    if ruta_prd is None:
        return None

    prd = leer_markdown(ruta_prd.read_bytes())
    huella = huella_markdown(prd)
    asociados = tecnicos_asociados(TECH_DOCS_PATH, huella)
    ruta_tecnico = st.selectbox(
        "Documento técnico asociado",
        asociados,
        index=None,
        format_func=lambda ruta: ruta.name,
        key=f"tecnico_guardado_{ruta_prd.name}_{huella}",
        disabled=not asociados,
    )
    if not asociados:
        st.caption("Este PRD no tiene documentos técnicos asociados.")
    if not st.button("Cargar documentos guardados", width="stretch"):
        return None
    tecnico = leer_markdown(ruta_tecnico.read_bytes()) if ruta_tecnico else None
    if tecnico and huella_del_documento_tecnico(tecnico) != huella:
        raise ValueError(
            "El documento técnico seleccionado ya no está asociado a este PRD."
        )
    return prd, tecnico


def subir_markdown() -> tuple[str, str | None] | None:
    with st.form("cargar_documentos", clear_on_submit=True):
        st.caption("Carga el PRD exportado y, si ya lo tienes, el documento técnico.")
        archivo_prd = st.file_uploader("PRD (.md)", type="md")
        archivo_tecnico = st.file_uploader(
            "Documento técnico (.md, opcional)", type="md"
        )
        cargar = st.form_submit_button(
            "Cargar documentos",
            help="Sustituye los documentos y la conversación de esta sesión.",
            width="stretch",
        )
    if not cargar:
        return None
    if archivo_prd is None:
        raise ValueError("Selecciona el archivo Markdown del PRD.")
    prd = leer_markdown(archivo_prd.getvalue())
    tecnico = leer_markdown(archivo_tecnico.getvalue()) if archivo_tecnico else None
    return prd, tecnico


def cargar_documentos() -> None:
    origen = st.selectbox(
        "Origen de los documentos", ["Archivos guardados", "Subir Markdown"]
    )
    try:
        seleccion = (
            seleccionar_guardados()
            if origen == "Archivos guardados"
            else subir_markdown()
        )
        if seleccion is None:
            return
        prd, tecnico = seleccion
        historias = extraer_historias(prd)
        huella = huella_del_documento_tecnico(tecnico) if tecnico else None
        if huella and huella != huella_markdown(prd):
            raise ValueError("El documento técnico corresponde a otra versión del PRD.")
    except OSError:
        st.error("No se pudieron leer los documentos guardados.")
        return
    except ValueError as error:
        st.error(str(error))
        return

    iniciar_estado(reiniciar=True)
    if tecnico:
        saludo = "He cargado los dos documentos. Elige una historia para empezar su especificación."
        if not historias:
            saludo = "He cargado los dos documentos. El PRD no contiene historias para especificar."
    else:
        saludo = (
            "He cargado el PRD. Puedes indicar tus preferencias técnicas o pulsar "
            "«Generar documento técnico»."
        )
    st.session_state.update(
        prd_markdown=prd,
        historias_disponibles=historias,
        documento_tecnico_markdown=tecnico,
        fase="tecnica",
        mensajes=[{"rol": "assistant", "contenido": saludo, "fase": "tecnica"}],
    )


def mostrar_turno(rol: str, contenido: str) -> None:
    with st.chat_message(rol):
        st.markdown(contenido)


def archivos_de_historia(titulo: str) -> ArchivosHistoria:
    estado = st.session_state
    posicion = list(estado.historias_disponibles).index(titulo) + 1
    identificador, nombre, prefijo = datos_historia(titulo, posicion)
    contexto = huella_markdown(
        "\n".join(
            (
                huella_markdown(estado.prd_markdown),
                huella_markdown(estado.documento_tecnico_markdown),
                titulo,
            )
        )
    )
    return ArchivosHistoria(identificador, nombre, prefijo, contexto)


def progreso_de_historia(titulo: str, archivos: ArchivosHistoria) -> dict:
    progresos = st.session_state.progreso_historias
    if titulo not in progresos:
        try:
            entregables = recuperar_entregables(ENTREGABLES_PATH, archivos)
        except (OSError, ValueError):
            st.warning(
                "No se pudieron leer los entregables guardados de esta historia."
            )
            entregables = {}
        progresos[titulo] = {
            "indice": max(0, len(entregables) - 1),
            "conversaciones": {},
            "entregables": entregables,
        }
    return progresos[titulo]


def desarrollar_historia(titulo: str, llm: ChatGoogleGenerativeAI | None) -> None:
    estado = st.session_state
    archivos = archivos_de_historia(titulo)
    progreso = progreso_de_historia(titulo, archivos)
    indice = progreso["indice"]
    etapa, clave, guia = ETAPAS_HISTORIA[indice]
    entregables = progreso["entregables"]
    turnos = progreso["conversaciones"].setdefault(etapa, [])

    with st.container():
        st.subheader(titulo)
        st.caption(f"Etapa {indice + 1} de {len(ETAPAS_HISTORIA)}: {etapa}")
        st.info(guia)
        for turno in turnos:
            mostrar_turno(turno["rol"], turno["contenido"])

        entrada = st.chat_input(
            "Aclara la historia o indica un ajuste…", disabled=llm is None
        )
        generar = st.button(f"Generar: {etapa}", disabled=llm is None, width="stretch")
        if llm is None:
            st.info("Introduce tu API key de Google para continuar.")

        mensaje = (entrada or "").strip()
        if llm is not None and (generar or mensaje):
            contexto = {
                "prd": estado.prd_markdown,
                "documento": estado.documento_tecnico_markdown,
                "historia": estado.historias_disponibles[titulo],
                "etapa": etapa,
                "guia": guia,
                "cabecera": cabecera_entregable(
                    etapa, archivos.identificador, archivos.nombre
                ),
                "entregables": "\n\n".join(
                    f"{nombre}:\n{texto}" for nombre, texto in entregables.items()
                )
                or "Todavía no hay entregables.",
            }
            peticion = (
                f"Redacta o actualiza el entregable de la etapa «{etapa}»."
                if generar
                else mensaje
            )
            if not generar:
                mostrar_turno("user", mensaje)
            with st.spinner("SpecLab está preparando su respuesta…"):
                try:
                    plantilla = (
                        DIRECTORIO / "plantillas" / f"{clave}-template.md"
                    ).read_text(encoding="utf-8")
                    for referencia in ("spec", "plan"):
                        plantilla = plantilla.replace(
                            f"]({referencia}.md)",
                            f"]({archivos.nombre_archivo(referencia)})",
                        )
                    contexto["plantilla"] = plantilla
                except OSError:
                    st.error(f"No se pudo leer la plantilla de «{etapa}».")
                    return
                try:
                    respuesta = trabajar_historia(
                        contexto, mensajes_para_modelo(turnos), peticion, llm
                    )
                except Exception as error:  # noqa: BLE001 - No mostrar detalles del proveedor.
                    st.error(
                        explicar_fallo_gemini(
                            error, "No se pudo completar la solicitud."
                        )
                    )
                else:
                    if generar:
                        nuevos = {**entregables, etapa: respuesta.strip()}
                        try:
                            guardar_entregables(ENTREGABLES_PATH, archivos, nuevos)
                        except OSError:
                            st.error(
                                "No se pudo guardar el borrador en el servidor. Vuelve a intentarlo."
                            )
                        else:
                            entregables[etapa] = nuevos[etapa]
                            st.success(
                                "Borrador guardado en el servidor. Puedes verlo en «Archivos generados»."
                            )
                    else:
                        turnos.extend(
                            [
                                {"rol": "user", "contenido": mensaje},
                                {"rol": "assistant", "contenido": respuesta},
                            ]
                        )
                        mostrar_turno("assistant", respuesta)

        if etapa in entregables and indice + 1 < len(ETAPAS_HISTORIA):
            siguiente = ETAPAS_HISTORIA[indice + 1][0]
            st.button(
                f"Aprobar y continuar: {siguiente}",
                on_click=progreso.update,
                args=({"indice": indice + 1},),
                width="stretch",
            )


def mostrar_entregables_historia(titulo: str) -> None:
    estado = st.session_state
    with st.expander("Historia del PRD"):
        st.markdown(estado.historias_disponibles[titulo])
    st.subheader("Entregables de la historia")
    archivos = archivos_de_historia(titulo)
    progreso = progreso_de_historia(titulo, archivos)
    with st.expander("Cargar Markdown de esta historia"):
        with st.form(f"cargar_entregables_{titulo}", clear_on_submit=True):
            st.caption(
                "Si sustituyes un documento, carga también sus fases posteriores actualizadas "
                "o vuelve a generarlas."
            )
            subidos = {
                etapa: st.file_uploader(f"{etapa} (.md)", type="md")
                for etapa, _, _ in ETAPAS_HISTORIA
            }
            cargar = st.form_submit_button("Cargar entregables", width="stretch")
        if cargar:
            try:
                textos = {
                    etapa: leer_markdown(archivo.getvalue())
                    for etapa, archivo in subidos.items()
                    if archivo is not None
                }
                if not textos:
                    raise ValueError("Selecciona al menos un entregable en Markdown.")
                actuales = progreso["entregables"]
                nuevos = incorporar_entregables(
                    actuales,
                    textos,
                    archivos.contexto,
                    archivos.identificador,
                    archivos.nombre,
                )
                guardar_entregables(ENTREGABLES_PATH, archivos, nuevos)
            except ValueError as error:
                st.error(str(error))
            except OSError:
                st.error("No se pudieron guardar los entregables en el servidor.")
            else:
                etapas = [etapa for etapa, _, _ in ETAPAS_HISTORIA]
                modificada = next(
                    (
                        i
                        for i, etapa in enumerate(etapas)
                        if actuales.get(etapa) != nuevos.get(etapa)
                    ),
                    len(etapas),
                )
                for etapa in etapas[modificada:]:
                    progreso["conversaciones"].pop(etapa, None)
                progreso.update(
                    entregables=nuevos, indice=min(len(nuevos), len(etapas) - 1)
                )
                st.success(
                    "Entregables guardados en el servidor. Puedes continuar en «Chat»."
                )

    entregables = progreso["entregables"]
    if not entregables:
        st.caption("La especificación aparecerá aquí cuando la generes o la cargues.")
    anteriores = {}
    for indice, (etapa, clave, _) in enumerate(ETAPAS_HISTORIA):
        if etapa not in entregables:
            break
        texto = entregables[etapa]
        with st.expander(etapa, expanded=indice == progreso["indice"]):
            st.markdown(texto)
            st.download_button(
                f"Descargar {etapa.lower()}",
                data=exportar_entregable(
                    texto, metadatos_entregable(clave, archivos.contexto, anteriores)
                ),
                file_name=archivos.nombre_archivo(clave),
                mime="text/markdown",
                on_click="ignore",
                icon=":material/download:",
                width="stretch",
            )
        anteriores[etapa] = texto


iniciar_estado()
estado = st.session_state
vista = estado.setdefault("vista_activa", "Chat")
destinos = ["Chat", "Archivos generados"]
if estado.get("admin_autenticado"):
    destinos.append(VISTA_ADMIN)
for columna, destino in zip(st.columns(len(destinos)), destinos):
    columna.button(
        destino,
        type="primary" if vista == destino else "secondary",
        width="stretch",
        on_click=estado.update,
        args=({"vista_activa": destino},),
    )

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

clave_configurada = obtener_api_key()
api_key = clave_manual.strip() or clave_configurada
with st.sidebar:
    mostrar_acceso_admin()

if vista == VISTA_ADMIN and estado.get("admin_autenticado"):
    mostrar_inspector_chroma(api_key)
    st.stop()

llm = None
if api_key:
    llm = ChatGoogleGenerativeAI(
        model=modelo,
        google_api_key=api_key,
        temperature=temperatura,
    )

with st.sidebar:
    st.subheader("Continuar con documentos")
    cargar_documentos()
    st.divider()
    historia_seleccionada = None
    if (
        estado.prd_markdown
        and estado.documento_tecnico_markdown
        and not estado.prd_pendiente
        and not estado.documento_tecnico_pendiente
    ):
        if estado.historias_disponibles:
            historia_seleccionada = st.selectbox(
                "Historia de usuario",
                [None, *estado.historias_disponibles],
                format_func=lambda titulo: titulo or "Conversación del producto",
                key="historia_seleccionada",
            )
        else:
            st.caption("El PRD no contiene historias de usuario.")

if vista == "Chat" and historia_seleccionada:
    desarrollar_historia(historia_seleccionada, llm)
elif vista == "Chat":
    with st.container():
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
            mostrar_turno(turno["rol"], turno["contenido"])

        if llm is not None and entrada and (mensaje := entrada.strip()):
            turno_usuario = {"rol": "user", "contenido": mensaje, "fase": estado.fase}
            if estado.mensajes[-1] != turno_usuario:
                estado.mensajes.append(turno_usuario)
                if estado.fase == "tecnica":
                    estado.preferencias_tecnicas.append(mensaje)
                    estado.documento_tecnico_pendiente = bool(
                        estado.documento_tecnico_markdown
                    )
                elif estado.prd is not None:
                    estado.prd_pendiente = True
                mostrar_turno("user", mensaje)
            historial = mensajes_para_modelo(estado.mensajes[:-1])
            estado.error = None

            with st.spinner("SpecLab está preparando su respuesta…"):
                try:
                    respuesta = responder_conversacion(
                        mensaje, historial, estado.fase, llm, estado.prd_markdown or ""
                    )
                except Exception as error:  # noqa: BLE001 - No mostrar detalles del proveedor.
                    estado.error = explicar_fallo_gemini(
                        error,
                        "No se pudo obtener una respuesta de Gemini. Puedes seguir en este hilo.",
                    )
                else:
                    estado.mensajes.append(
                        {
                            "rol": "assistant",
                            "contenido": respuesta,
                            "fase": estado.fase,
                        }
                    )
                    mostrar_turno("assistant", respuesta)

hay_idea = any(
    turno["rol"] == "user" and turno["fase"] == "producto" for turno in estado.mensajes
)
csv_historias = (
    historias_a_csv(estado.prd)
    if estado.prd is not None and estado.prd.historias_usuario
    else None
)
with st.sidebar:
    solicitar_prd = st.button(
        "Generar PRD",
        disabled=llm is None or not hay_idea or bool(historia_seleccionada),
        width="stretch",
    )
    solicitar_documento = st.button(
        "Generar documento técnico",
        disabled=(
            llm is None
            or not estado.prd_markdown
            or estado.prd_pendiente
            or bool(historia_seleccionada)
        ),
        help="Genera o actualiza primero el PRD. Las preferencias técnicas son opcionales.",
        width="stretch",
    )
    if estado.prd is not None and not historia_seleccionada:
        if estado.fase == "producto":
            st.button(
                "Volver a preferencias técnicas",
                on_click=estado.update,
                args=({"fase": "tecnica"},),
                width="stretch",
            )
        else:
            st.button(
                "Corregir requisitos del producto",
                on_click=estado.update,
                args=({"fase": "producto"},),
                width="stretch",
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
        width="stretch",
    )
    st.button(
        "Vaciar sesión",
        on_click=iniciar_estado,
        kwargs={"reiniciar": True},
        width="stretch",
    )

if solicitar_prd and llm is not None:
    estado.error = None
    turnos_producto = [
        turno for turno in estado.mensajes if turno["fase"] == "producto"
    ]
    with st.spinner("Generando el PRD…"):
        try:
            prd = generar_prd(mensajes_para_modelo(turnos_producto), llm, estado.prd)
            markdown = prd_a_markdown(prd)
            historias = extraer_historias(markdown)
            ruta = guardar_markdown(markdown, PRD_PATH, "PRD")
        except ErrorGuardado as error:
            estado.error = str(error)
        except (OutputParserException, ValueError):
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
            if markdown != estado.prd_markdown:
                estado.progreso_historias.clear()
                estado.documento_tecnico_pendiente = bool(
                    estado.documento_tecnico_markdown
                )
            estado.prd = prd
            estado.prd_markdown = markdown
            estado.historias_disponibles = historias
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
    requisitos = (
        [estado.prd.introduccion, *estado.prd.objetivos]
        if estado.prd
        else [estado.prd_markdown]
    )
    consulta = "\n".join([*requisitos, preferencias])
    with st.spinner("Generando el documento técnico…"):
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
            markdown = documento_tecnico_a_markdown(
                documento, prd_markdown=estado.prd_markdown
            )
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
            if markdown != estado.documento_tecnico_markdown:
                estado.progreso_historias.clear()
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
            st.rerun()

if estado.error and not historia_seleccionada:
    st.error(estado.error)

if vista == "Archivos generados":
    st.subheader("Archivos generados")
    if historia_seleccionada:
        mostrar_entregables_historia(historia_seleccionada)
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
                width="stretch",
            )
            if csv_historias is not None:
                st.download_button(
                    "Descargar historias de usuario (CSV)",
                    data=csv_historias,
                    file_name="historias_usuario.csv",
                    mime="text/csv; charset=utf-8",
                    on_click="ignore",
                    icon=":material/download:",
                    width="stretch",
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
                width="stretch",
            )
    st.divider()
    st.subheader("Fuentes recuperadas")
    if estado.fuentes_recuperadas:
        st.markdown("\n".join(f"- `{fuente}`" for fuente in estado.fuentes_recuperadas))
    else:
        st.caption("Se mostrarán al generar el documento técnico.")
