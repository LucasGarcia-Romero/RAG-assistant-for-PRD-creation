"""Carga cada Markdown con Unstructured y lo indexa como un documento en ChromaDB."""

from getpass import getpass
from time import sleep

import chromadb
from langchain_community.document_loaders import UnstructuredMarkdownLoader
from langchain_google_genai import GoogleGenerativeAIEmbeddings

from config import (
    BATCH_SIZE,
    CHROMA_DB_PATH,
    COLLECTION_NAME,
    CORPUS_PATH,
    EMBEDDING_MODEL,
    obtener_api_key,
)


def indexar() -> None:
    """Actualiza el índice con un registro por archivo Markdown."""
    api_key = obtener_api_key()
    if not api_key:
        api_key = getpass("Introduce tu API key de Google (entrada oculta): ").strip()
    if not api_key:
        raise ValueError(
            "La API key no puede estar vacía. No se ha modificado la base."
        )

    archivos = sorted(
        archivo
        for archivo in CORPUS_PATH.rglob("*")
        if archivo.is_file() and archivo.suffix.lower() == ".md"
    )
    if not archivos:
        raise ValueError(f"No hay documentos Markdown en {CORPUS_PATH}")

    fuentes: list[str] = []
    textos: list[str] = []
    for archivo in archivos:
        documentos = UnstructuredMarkdownLoader(str(archivo), mode="single").load()
        if len(documentos) != 1 or not documentos[0].page_content.strip():
            raise ValueError(
                f"No se pudo cargar un documento completo de {archivo.name}"
            )
        fuentes.append(archivo.relative_to(CORPUS_PATH.parent).as_posix())
        textos.append(documentos[0].page_content)

    # Generar todos los embeddings antes de tocar el índice conserva el anterior si Gemini falla.
    embeddings = GoogleGenerativeAIEmbeddings(
        model=EMBEDDING_MODEL, google_api_key=api_key
    )
    vectores: list[list[float]] = []
    for inicio in range(0, len(textos), BATCH_SIZE):
        lote = textos[inicio : inicio + BATCH_SIZE]
        try:
            vectores.extend(embeddings.embed_documents(lote, batch_size=BATCH_SIZE))
        except Exception as error:
            # LangChain conserva el error HTTP de Gemini como causa.
            if getattr(error.__cause__, "code", None) != 429:
                raise
            print(
                "Gemini agotó la cuota por minuto. Reintentando este lote en 60 segundos.",
                flush=True,
            )
            sleep(60)
            vectores.extend(embeddings.embed_documents(lote, batch_size=BATCH_SIZE))

    cliente = chromadb.PersistentClient(path=str(CHROMA_DB_PATH))
    coleccion = cliente.get_or_create_collection(
        COLLECTION_NAME,
        embedding_function=None,
        configuration={"hnsw": {"space": "cosine"}},
    )
    coleccion.upsert(
        ids=fuentes,
        documents=textos,
        embeddings=vectores,
        metadatas=[{"source": fuente} for fuente in fuentes],
    )
    fuentes_obsoletas = set(coleccion.get(include=[])["ids"]).difference(fuentes)
    if fuentes_obsoletas:
        coleccion.delete(ids=sorted(fuentes_obsoletas))

    print(f"{coleccion.count()} documentos indexados en {CHROMA_DB_PATH}.")


if __name__ == "__main__":
    indexar()
