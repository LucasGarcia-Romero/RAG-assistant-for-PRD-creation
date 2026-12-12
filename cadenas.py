from langchain_core.messages import BaseMessage
from langchain_google_genai import ChatGoogleGenerativeAI

from esquemas import PRD, DocumentoTecnico
from prompts import (
    CONVERSACION_PRODUCTO_PROMPT,
    CONVERSACION_TECNICA_PROMPT,
    DOCUMENTO_TECNICO_PROMPT,
    HISTORIA_PROMPT,
    PRD_PROMPT,
)


def responder_conversacion(
    mensaje: str,
    historial: list[BaseMessage],
    fase: str,
    llm: ChatGoogleGenerativeAI,
    prd_markdown: str = "",
) -> str:
    """Ejecuta la cadena de conversación adecuada para la fase controlada por Python."""
    prompt = (
        CONVERSACION_PRODUCTO_PROMPT
        if fase == "producto"
        else CONVERSACION_TECNICA_PROMPT
    )
    cadena = prompt | llm
    respuesta = cadena.invoke(
        {"historial": historial, "mensaje": mensaje, "prd": prd_markdown}
    )
    texto = respuesta.text.strip()
    if not texto:
        raise ValueError("El modelo devolvió una respuesta vacía.")
    return texto


def trabajar_historia(
    contexto: dict[str, str],
    historial: list[BaseMessage],
    mensaje: str,
    llm: ChatGoogleGenerativeAI,
) -> str:
    """Conversa o redacta el entregable de la etapa seleccionada."""
    cadena = HISTORIA_PROMPT | llm
    respuesta = cadena.invoke({**contexto, "historial": historial, "mensaje": mensaje})
    texto = respuesta.text.strip()
    if not texto:
        raise ValueError("El modelo devolvió una respuesta vacía.")
    return texto


def generar_prd(
    historial: list[BaseMessage],
    llm: ChatGoogleGenerativeAI,
    anterior: PRD | None = None,
) -> PRD:
    """Genera un PRD validado, incorporando las correcciones al documento previo."""
    cadena = PRD_PROMPT | llm.with_structured_output(PRD)
    resultado = cadena.invoke(
        {
            "historial": historial,
            "prd_anterior": anterior.model_dump_json()
            if anterior
            else "No existe un PRD previo.",
        }
    )
    return PRD.model_validate(resultado)


def generar_documento_tecnico(
    prd_markdown: str,
    preferencias: str,
    contexto: str,
    llm: ChatGoogleGenerativeAI,
) -> DocumentoTecnico:
    """Genera una propuesta técnica estructurada a partir del contexto recuperado."""
    cadena = DOCUMENTO_TECNICO_PROMPT | llm.with_structured_output(DocumentoTecnico)
    resultado = cadena.invoke(
        {"prd": prd_markdown, "preferencias": preferencias, "contexto": contexto}
    )
    return DocumentoTecnico.model_validate(resultado)
