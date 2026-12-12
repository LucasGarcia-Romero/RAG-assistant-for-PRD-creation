"""Exportaciones deterministas desde datos validados: no requieren un LLM."""

import csv
from datetime import UTC, datetime
from io import StringIO
from pathlib import Path
from tempfile import TemporaryDirectory
from uuid import uuid4

from esquemas import PRD, DocumentoTecnico
from importadores import PREFIJO_HUELLA_PRD, huella_markdown


class ErrorGuardado(OSError):
    """No se pudo guardar una exportación en disco."""


def guardar_markdown(markdown: str, carpeta: Path, prefijo: str) -> Path:
    """Guarda cada versión en un archivo nuevo y publica solo escrituras completas."""
    fecha = datetime.now(UTC).strftime("%Y%m%dT%H%M%SZ")
    destino = carpeta / f"{prefijo}_{fecha}_{uuid4().hex}.md"
    try:
        carpeta.mkdir(parents=True, exist_ok=True)
        with TemporaryDirectory(dir=carpeta) as temporal:
            borrador = Path(temporal) / destino.name
            borrador.write_text(markdown, encoding="utf-8", newline="\n")
            borrador.replace(destino)
    except OSError as error:
        raise ErrorGuardado(
            f"No se pudo guardar el archivo en `{carpeta.name}/`."
        ) from error
    return destino


def prd_a_markdown(prd: PRD) -> str:
    bloques = [
        "# PRD",
        "## Introducción",
        prd.introduccion,
        "## Objetivos de la aplicación",
    ]
    bloques.append(
        "\n".join(f"- {objetivo}" for objetivo in prd.objetivos) or "Por definir."
    )

    bloques.append("## Casos de uso")
    if prd.casos_uso:
        tabla = ["| ID | Nombre | Actor | Descripción |", "| --- | --- | --- | --- |"]
        for caso in prd.casos_uso:
            celdas = (caso.identificador, caso.nombre, caso.actor, caso.descripcion)
            escapadas = (
                " ".join(celda.splitlines()).replace("\\", "\\\\").replace("|", r"\|")
                for celda in celdas
            )
            tabla.append("| " + " | ".join(escapadas) + " |")
        bloques.append("\n".join(tabla))
    else:
        bloques.append("Por definir.")

    bloques.append("## Historias de usuario")
    if not prd.historias_usuario:
        bloques.append("Por definir.")
    for historia in prd.historias_usuario:
        bloques.extend(
            [
                f"### {historia.identificador} — {historia.titulo}",
                f"**Caso de uso:** {historia.caso_uso_asociado}",
                historia.enunciado,
                "**Criterios de aceptación**\n\n"
                + "\n".join(
                    f"- {criterio}" for criterio in historia.criterios_aceptacion
                ),
            ]
        )

    if prd.cuestiones_pendientes:
        bloques.extend(
            [
                "## Cuestiones pendientes",
                "\n".join(f"- {cuestion}" for cuestion in prd.cuestiones_pendientes),
            ]
        )

    return "\n\n".join(bloques) + "\n"


def documento_tecnico_a_markdown(
    documento: DocumentoTecnico, *, prd_markdown: str | None = None
) -> str:
    tecnologias = [
        f"- **{tecnologia.nombre}** ({tecnologia.estado}): {tecnologia.funcion}\n"
        f"  - Justificación: {tecnologia.justificacion}"
        for tecnologia in documento.tecnologias
    ]
    bloques = [
        "# Documento técnico",
        "## Contexto y restricciones",
        documento.contexto_restricciones,
        "## Tecnologías",
        "\n".join(tecnologias) or "Por definir.",
        "## Organización e integración",
        documento.organizacion_integracion,
        "## Reglas de desarrollo",
        "\n".join(f"- {regla}" for regla in documento.reglas_desarrollo)
        or "Por definir.",
        "## Fuentes utilizadas",
        "\n".join(f"- `{fuente.fuente}`: {fuente.uso}" for fuente in documento.fuentes)
        or "No se citaron fuentes del corpus.",
        "## Decisiones pendientes",
        "\n".join(f"- {decision}" for decision in documento.decisiones_pendientes)
        or "No se indican decisiones pendientes.",
    ]
    if prd_markdown is not None:
        bloques.insert(0, f"{PREFIJO_HUELLA_PRD}{huella_markdown(prd_markdown)} -->")
    return "\n\n".join(bloques) + "\n"


def historias_a_csv(prd: PRD) -> str:
    """Exporta una fila por historia en el formato del ejemplo de Jira."""
    with StringIO(newline="") as salida:
        escritor = csv.writer(salida)
        escritor.writerow(("Summary", "Issue Type", "Description", "Labels"))
        for historia in prd.historias_usuario:
            criterios = "\n".join(
                f"- {criterio}" for criterio in historia.criterios_aceptacion
            )
            descripcion = (
                f"{historia.enunciado}\n\n"
                f"Caso de uso: {historia.caso_uso_asociado}\n\n"
                f"Criterios de aceptación:\n{criterios}"
            )
            escritor.writerow(
                (
                    f"{historia.identificador}. {historia.titulo}",
                    "Story",
                    descripcion,
                    "speclab",
                )
            )
        return salida.getvalue()
