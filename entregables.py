import json
import re
import unicodedata
from dataclasses import dataclass
from pathlib import Path
from tempfile import TemporaryDirectory
from time import time_ns
from uuid import uuid4

from importadores import huella_markdown, leer_markdown

ETAPAS_HISTORIA = (
    (
        "Especificación",
        "spec",
        "Define el alcance, los requisitos, los escenarios y casos límite.",
    ),
    (
        "Plan",
        "plan",
        "Describe los componentes, el orden de implementación y la verificación.",
    ),
    (
        "Tareas",
        "tasks",
        "Define tareas verificables, sus dependencias y los requisitos que cubren.",
    ),
)
MARCA = "<!-- speclab-entregable: "


@dataclass(frozen=True)
class ArchivosHistoria:
    identificador: str
    nombre: str
    prefijo: str
    contexto: str

    def nombre_archivo(self, clave: str) -> str:
        return f"{self.prefijo}_{clave}.md"


def datos_historia(encabezado: str, posicion: int) -> tuple[str, str, str]:
    partes = re.split(r"\s+[-–—]\s+|\.\s+|:\s+", encabezado, maxsplit=1)
    identificador, nombre = partes if len(partes) == 2 else ("", encabezado)
    numero = re.search(r"\d+$", identificador)
    prefijo = f"{int(numero[0]) if numero else posicion:03d}"
    ascii_nombre = (
        unicodedata.normalize("NFKD", nombre).encode("ascii", "ignore").decode()
    )
    slug = re.sub(r"[^a-z0-9]+", "_", ascii_nombre.lower()).strip("_") or "historia"
    return identificador, nombre, f"{prefijo}_{slug}"


def cabecera_entregable(etapa: str, identificador: str, nombre: str) -> str:
    return "# " + " · ".join(filter(None, (etapa, identificador, nombre)))


def metadatos_entregable(clave: str, contexto: str, anteriores: dict[str, str]) -> dict:
    return {
        "etapa": clave,
        "contexto": contexto,
        "dependencias": {
            etapa: huella_markdown(texto) for etapa, texto in anteriores.items()
        },
    }


def exportar_entregable(markdown: str, metadatos: dict) -> str:
    return f"{MARCA}{json.dumps(metadatos)} -->\n\n{markdown.strip()}\n"


def importar_entregable(markdown: str, cabecera: str, esperados: dict) -> str:
    linea, _, resto = markdown.strip().partition("\n")
    if linea.startswith(MARCA):
        try:
            metadatos = json.loads(linea.removeprefix(MARCA).removesuffix(" -->"))
        except ValueError as error:
            raise ValueError(
                "El archivo tiene metadatos de SpecLab no válidos."
            ) from error
        if not linea.endswith(" -->") or not isinstance(metadatos, dict):
            raise ValueError("El archivo tiene metadatos de SpecLab no válidos.")
        if any(
            metadatos.get(campo) != esperados[campo] for campo in ("etapa", "contexto")
        ):
            raise ValueError(
                "El archivo pertenece a otra etapa, historia o versión de los documentos base."
            )
        if metadatos.get("dependencias") != esperados["dependencias"]:
            raise ValueError(
                "El archivo requiere otra versión de los entregables previos."
            )
        if not resto.strip():
            raise ValueError("El archivo no contiene un entregable.")
        return resto.strip()

    # Los ejemplos anteriores a los metadatos identifican la historia en su título.
    if linea.strip().casefold() != cabecera.casefold() or not resto.strip():
        raise ValueError(
            f"El archivo debe corresponder al encabezado «{cabecera[2:]}»."
        )
    return markdown.strip()


def incorporar_entregables(
    actuales: dict[str, str],
    archivos: dict[str, str],
    contexto: str,
    identificador: str,
    nombre: str,
) -> dict[str, str]:
    """Valida la carga en orden antes de sustituir ningún entregable."""
    nuevos: dict[str, str] = {}
    cambio_anterior = False
    for indice, (etapa, clave, _) in enumerate(ETAPAS_HISTORIA):
        anterior = actuales.get(etapa)
        if etapa in archivos:
            if len(nuevos) != indice:
                raise ValueError(
                    f"Antes de cargar «{etapa}», carga o genera sus entregables previos."
                )
            cabecera = cabecera_entregable(etapa, identificador, nombre)
            metadatos = metadatos_entregable(clave, contexto, nuevos)
            try:
                nuevos[etapa] = importar_entregable(
                    archivos[etapa], cabecera, metadatos
                )
            except ValueError as error:
                raise ValueError(f"{etapa}: {error}") from error
            cambio_anterior |= nuevos[etapa] != anterior
        elif anterior is not None and not cambio_anterior:
            nuevos[etapa] = anterior
    return nuevos


def guardar_entregables(
    carpeta: Path, historia: ArchivosHistoria, entregables: dict[str, str]
) -> None:
    """Publica una versión completa en la misma carpeta, sin sobrescribir las anteriores."""
    carpeta.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(dir=carpeta) as temporal:
        borrador = Path(temporal) / "entregables"
        borrador.mkdir()
        anteriores: dict[str, str] = {}
        for etapa, clave, _ in ETAPAS_HISTORIA:
            if etapa not in entregables:
                break
            texto = entregables[etapa]
            markdown = exportar_entregable(
                texto, metadatos_entregable(clave, historia.contexto, anteriores)
            )
            (borrador / historia.nombre_archivo(clave)).write_text(
                markdown, encoding="utf-8", newline="\n"
            )
            anteriores[etapa] = texto
        destino = carpeta / f"{historia.contexto[:20]}_{time_ns()}_{uuid4().hex[:8]}"
        borrador.rename(destino)


def recuperar_entregables(carpeta: Path, historia: ArchivosHistoria) -> dict[str, str]:
    """Recupera el último conjunto publicado y vuelve a comprobar sus dependencias."""
    ultima = max(carpeta.glob(f"{historia.contexto[:20]}_*"), default=None)
    if ultima is None:
        return {}
    archivos = {}
    for etapa, clave, _ in ETAPAS_HISTORIA:
        ruta = ultima / historia.nombre_archivo(clave)
        if ruta.is_file():
            archivos[etapa] = leer_markdown(ruta.read_bytes())
    return incorporar_entregables(
        {}, archivos, historia.contexto, historia.identificador, historia.nombre
    )
