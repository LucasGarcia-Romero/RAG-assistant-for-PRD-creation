"""Panel de administración para inspeccionar el índice técnico."""

import logging
import os
from hmac import compare_digest
from pathlib import PurePosixPath

import streamlit as st

from config import COLLECTION_NAME, SEARCH_K
from rag import abrir_coleccion, recuperar_documentos

logger = logging.getLogger(__name__)

VISTA_ADMIN = "Inspeccionar base de datos"
REGISTROS_POR_PAGINA = 25
LONGITUD_VISTA_PREVIA = 180


def mostrar_acceso_admin() -> None:
    estado = st.session_state
    if estado.get("admin_autenticado"):
        if st.button("Cerrar sesión de admin"):
            estado.pop("admin_autenticado")
            if estado.vista_activa == VISTA_ADMIN:
                estado.vista_activa = "Chat"
            st.rerun()
        return

    with st.expander("Acceso de admin"):
        with st.form("acceso_admin", clear_on_submit=True):
            usuario = st.text_input("Usuario")
            password = st.text_input("Contraseña", type="password")
            enviar = st.form_submit_button("Entrar")

        if enviar:
            password_admin = os.environ.get("ADMIN_PASSWORD", "admin")
            if (
                usuario == "admin"
                and password_admin
                and compare_digest(password.encode(), password_admin.encode())
            ):
                estado.admin_autenticado = True
                estado.vista_activa = VISTA_ADMIN
                st.rerun()
            st.error("Usuario o contraseña incorrectos.")


def nombre_documento(fuente: str) -> str:
    return PurePosixPath(fuente.replace("\\", "/")).name or fuente


def mostrar_listado() -> None:
    _, coleccion = abrir_coleccion()
    total = coleccion.count()
    if not total:
        st.info("La colección no contiene registros.")
        return

    st.caption(f"{total} registros en total.")
    paginas = (total + REGISTROS_POR_PAGINA - 1) // REGISTROS_POR_PAGINA
    pagina = st.number_input("Página", min_value=1, max_value=paginas, step=1)
    registros = coleccion.get(
        limit=REGISTROS_POR_PAGINA,
        offset=(pagina - 1) * REGISTROS_POR_PAGINA,
        include=["documents", "metadatas", "embeddings"],
    )
    documentos = registros["documents"]
    metadatas = registros["metadatas"]
    vectores = registros["embeddings"]
    filas = []
    for posicion, id_registro in enumerate(registros["ids"]):
        metadatos = None if metadatas is None else metadatas[posicion]
        texto = None if documentos is None else documentos[posicion]
        fuente = (metadatos or {}).get("source") or id_registro
        comienzo = " ".join((texto or "").split())
        if len(comienzo) > LONGITUD_VISTA_PREVIA:
            comienzo = comienzo[:LONGITUD_VISTA_PREVIA] + "…"
        vector = None if vectores is None else vectores[posicion]
        filas.append(
            {
                "Nombre": nombre_documento(fuente),
                "Comienzo del texto": comienzo,
                "Embedding creado": (
                    "Sí" if vector is not None and len(vector) else "No"
                ),
            }
        )
    st.dataframe(filas, hide_index=True)


def mostrar_consulta(api_key: str) -> None:
    with st.form("consulta_chroma"):
        consulta = st.text_input("Consulta de texto")
        cantidad = st.number_input(
            "Máximo de resultados", min_value=1, max_value=25, value=SEARCH_K, step=1
        )
        buscar = st.form_submit_button("Buscar por similitud", disabled=not api_key)

    if not api_key:
        st.info("Configura la API key de Google en la barra lateral para buscar.")
    if not buscar:
        return
    if not consulta.strip():
        st.warning("Escribe una consulta.")
        return

    with st.spinner("Buscando documentos…"):
        documentos = recuperar_documentos(consulta, api_key, cantidad)
    if not documentos:
        st.info("No se encontraron documentos.")
        return

    for posicion, documento in enumerate(documentos, start=1):
        fuente = documento.metadata.get("source") or documento.id or "Sin nombre"
        with st.expander(
            f"{posicion}. {nombre_documento(fuente)}", expanded=posicion == 1
        ):
            st.caption(f"Fuente: {fuente}")
            st.text(documento.page_content)


def mostrar_inspector_chroma(api_key: str) -> None:
    st.subheader(VISTA_ADMIN)
    st.caption(f"Colección: {COLLECTION_NAME}")
    modo = st.radio("Modo de inspección", ("Listado", "Consulta"), horizontal=True)
    try:
        if modo == "Listado":
            mostrar_listado()
        else:
            mostrar_consulta(api_key)
    except LookupError as error:
        st.warning(str(error))
    except Exception:
        logger.exception("No se pudo inspeccionar el índice técnico")
        st.error("No se pudo completar la operación en ChromaDB.")
