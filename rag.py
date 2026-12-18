"""Recuperación de documentación técnica desde ChromaDB."""

import chromadb
from chromadb.errors import NotFoundError
from langchain_chroma import Chroma
from langchain_core.documents import Document
from langchain_google_genai import GoogleGenerativeAIEmbeddings

from config import CHROMA_DB_PATH, COLLECTION_NAME, EMBEDDING_MODEL

MENSAJE_INDICE_NO_DISPONIBLE = (
    "El índice técnico no está disponible. Ejecuta python indexador.py."
)


def abrir_coleccion() -> tuple[chromadb.ClientAPI, chromadb.Collection]:
    """Abre la colección técnica existente sin crear una nueva."""
    if not (CHROMA_DB_PATH / "chroma.sqlite3").is_file():
        raise LookupError(MENSAJE_INDICE_NO_DISPONIBLE)
    cliente = chromadb.PersistentClient(path=str(CHROMA_DB_PATH))
    try:
        coleccion = cliente.get_collection(COLLECTION_NAME, embedding_function=None)
    except NotFoundError as error:
        raise LookupError(MENSAJE_INDICE_NO_DISPONIBLE) from error
    return cliente, coleccion


def recuperar_documentos(consulta: str, api_key: str, k: int) -> list[Document]:
    """Recupera hasta k documentos enteros con su ruta de origen."""
    consulta = consulta.strip()
    if not consulta or k < 1:
        return []

    cliente, coleccion = abrir_coleccion()
    cantidad = coleccion.count()
    if not cantidad:
        raise LookupError(MENSAJE_INDICE_NO_DISPONIBLE)

    embeddings = GoogleGenerativeAIEmbeddings(
        model=EMBEDDING_MODEL, google_api_key=api_key
    )
    indice = Chroma(
        client=cliente,
        collection_name=COLLECTION_NAME,
        embedding_function=embeddings,
        create_collection_if_not_exists=False,
    )
    return indice.similarity_search(consulta, k=min(k, cantidad))
