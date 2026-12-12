import os
from pathlib import Path

from dotenv import load_dotenv

DIRECTORIO = Path(__file__).resolve().parent
CORPUS_PATH = DIRECTORIO / "corpus"
CHROMA_DB_PATH = DIRECTORIO / "chroma_db"
PRD_PATH = DIRECTORIO / "PRD"
TECH_DOCS_PATH = DIRECTORIO / "tech_docs"
ENTREGABLES_PATH = DIRECTORIO / "entregables_historia"
COLLECTION_NAME = "speclab_cosine"
EMBEDDING_MODEL = "gemini-embedding-001"
MODELOS = ["gemini-flash-latest", "gemini-pro-latest"]
TEMPERATURE = 0.2
SEARCH_K = 3
BATCH_SIZE = 16


def obtener_api_key() -> str:
    """Lee la clave de Gemini sin sustituir la configuración del entorno."""
    load_dotenv(DIRECTORIO / ".env")
    return os.environ.get("GOOGLE_API_KEY", "").strip()
