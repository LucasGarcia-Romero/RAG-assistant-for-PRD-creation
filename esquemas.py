"""Estructuras de los dos documentos que genera SpecLab.

Las clases internas describen sus elementos. Los campos son obligatorios;
Pydantic comprueba los tipos, pero no la corrección del contenido generado.
"""
from typing import Annotated, Literal, Self

from pydantic import BaseModel, Field, StringConstraints, model_validator

Texto = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1)]


class PRD(BaseModel):
    """Documento de requisitos del producto."""

    class CasoUso(BaseModel):
        identificador: Texto
        nombre: Texto
        actor: Texto
        descripcion: Texto

    class HistoriaUsuario(BaseModel):
        identificador: Texto
        titulo: Texto
        caso_uso_asociado: Texto
        enunciado: Texto
        criterios_aceptacion: list[Texto] = Field(min_length=1)

    introduccion: Texto
    objetivos: list[Texto]
    casos_uso: list[CasoUso]
    historias_usuario: list[HistoriaUsuario]
    cuestiones_pendientes: list[Texto] = Field(default_factory=list)

    @model_validator(mode="after")
    def validar_referencias(self) -> Self:
        ids_casos = {caso.identificador for caso in self.casos_uso}
        if len(ids_casos) != len(self.casos_uso):
            raise ValueError("Los identificadores de los casos de uso deben ser únicos.")

        ids_historias = {historia.identificador for historia in self.historias_usuario}
        if len(ids_historias) != len(self.historias_usuario):
            raise ValueError("Los identificadores de las historias deben ser únicos.")

        for historia in self.historias_usuario:
            if historia.caso_uso_asociado not in ids_casos:
                raise ValueError(
                    f"La historia {historia.identificador} referencia un caso de uso "
                    f"inexistente: {historia.caso_uso_asociado}."
                )
        return self


class DocumentoTecnico(BaseModel):
    """Tecnologías y criterios de desarrollo propuestos para el producto."""

    class TecnologiaSeleccionada(BaseModel):
        nombre: Texto
        funcion: Texto
        justificacion: Texto
        estado: Literal["confirmada", "propuesta", "pendiente"]

    class FuenteTecnica(BaseModel):
        fuente: Texto
        uso: Texto

    contexto_restricciones: Texto
    tecnologias: list[TecnologiaSeleccionada]
    organizacion_integracion: Texto
    reglas_desarrollo: list[Texto]
    fuentes: list[FuenteTecnica]
    decisiones_pendientes: list[Texto]
