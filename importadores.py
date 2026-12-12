import re
from hashlib import sha256
from pathlib import Path

PREFIJO_HUELLA_PRD = "<!-- speclab-prd-sha256: "


def huella_markdown(markdown: str) -> str:
    """Identifica una versión de un documento por su contenido."""
    normalizado = markdown.replace("\r\n", "\n").replace("\r", "\n").strip()
    return sha256(normalizado.encode("utf-8")).hexdigest()


def huella_del_documento_tecnico(markdown: str) -> str | None:
    marca = re.fullmatch(
        rf"{PREFIJO_HUELLA_PRD}([0-9a-f]{{64}}) -->",
        markdown.partition("\n")[0].strip(),
    )
    return marca[1] if marca else None


def tecnicos_asociados(carpeta: Path, huella: str) -> list[Path]:
    archivos = []
    for ruta in sorted(carpeta.glob("*.md"), reverse=True):
        try:
            with ruta.open(encoding="utf-8-sig") as archivo:
                if huella_del_documento_tecnico(archivo.readline()) == huella:
                    archivos.append(ruta)
        except (OSError, UnicodeError):
            continue
    return archivos


def leer_markdown(datos: bytes) -> str:
    """Lee un Markdown UTF-8, incluidos archivos con BOM o saltos de Windows."""
    try:
        markdown = datos.decode("utf-8-sig").replace("\r\n", "\n").replace("\r", "\n")
    except UnicodeDecodeError as error:
        raise ValueError(
            "Los archivos Markdown deben estar codificados en UTF-8."
        ) from error
    if not markdown.strip() or "\0" in markdown:
        raise ValueError("Selecciona archivos Markdown de texto que no estén vacíos.")
    return markdown


def extraer_historias(prd: str) -> dict[str, str]:
    """Indexa las historias por su encabezado en el Markdown del PRD."""
    seccion = re.search(
        r"^##[ \t]+(?:\d+\.[ \t]+)?Historias de usuario[ \t]*$",
        prd,
        re.MULTILINE | re.IGNORECASE,
    )
    if seccion is None:
        raise ValueError("El PRD debe incluir un apartado «## Historias de usuario».")

    contenido = re.split(
        r"^#{1,2}[ \t]+", prd[seccion.end() :], maxsplit=1, flags=re.MULTILINE
    )[0]
    encabezados = list(re.finditer(r"^###[ \t]+(.+)$", contenido, re.MULTILINE))
    historias = {}
    for indice, encabezado in enumerate(encabezados):
        titulo = encabezado[1].strip()
        if not titulo or titulo in historias:
            raise ValueError(
                "Los encabezados de las historias deben ser únicos y no estar vacíos."
            )
        fin = (
            encabezados[indice + 1].start()
            if indice + 1 < len(encabezados)
            else len(contenido)
        )
        historias[titulo] = contenido[encabezado.start() : fin].strip()
    return historias
