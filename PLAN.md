# Plan de implementación — 101_SpecLab

**Referencia:** `MUIA_PLNA_U6_Laboratorio_3.pdf`, pp. 3–7.

El objetivo es convertir una idea inicial de producto en un PRD y un documento técnico revisables y descargables desde un único hilo. El repositorio ya declara las dependencias principales; todavía hay que implementar la aplicación e incorporar el corpus Markdown del profesorado.

## Arquitectura propuesta

Streamlit será el punto de entrada. Python controlará las acciones disponibles: conversar, generar o revisar el PRD y generar o revisar el documento técnico. Habrá una cadena de LangChain por tarea, con modelos Pydantic para validar los documentos y ChromaDB como índice del corpus. El flujo no utilizará LangGraph ni agentes autónomos.

## Fases de implementación

| Fase | Trabajo | Criterio de aceptación |
| --- | --- | --- |
| 1. Configuración y modelos | Preparar el punto de entrada, configurar el proveedor del modelo y definir los esquemas Pydantic de ambos documentos. | Se pueden validar ejemplos de ambos documentos y se rechazan campos obligatorios ausentes, identificadores duplicados y referencias a casos de uso inexistentes. |
| 2. Chat y estado | Implementar un único hilo por sesión. Conservar mensajes, decisiones confirmadas, restricciones, cuestiones pendientes y últimas versiones válidas. | Tras varios turnos, el asistente reutiliza las respuestas, aclara solo lo que falta y distingue entre una propuesta y una decisión confirmada. |
| 3. Corpus y recuperación | Cargar cada Markdown completo, sin fragmentación ni solapamiento, según la plantilla del profesorado. Generar un embedding por documento y guardar su ruta de origen en ChromaDB. | Una búsqueda devuelve documentos pertinentes con su procedencia y reindexar no crea duplicados. |
| 4. Generación y revisión del PRD | Usar el historial, las decisiones y el PRD anterior al incorporar correcciones. Mantener los identificadores de los elementos que siguen vigentes. | Se puede corregir el PRD sin perder requisitos no afectados ni consultar el índice. Una salida inválida o un fallo del proveedor se comunica y deja intacta la última versión válida. |
| 5. Generación y revisión técnica | Partir del PRD vigente y de las preferencias del usuario. Consultar el corpus al generar el documento o si una revisión requiere conocimiento técnico nuevo. Validar que las fuentes citadas correspondan a los documentos recuperados. | El documento explica el papel de cada tecnología, justifica las propuestas y avisa si el corpus no ofrece evidencia suficiente. Una corrección editorial no vuelve a consultar el índice. |
| 6. Vista previa y descargas | Mostrar ambos documentos y ofrecer un botón con icono para descargar cada uno en Markdown. Si cambia el PRD o una decisión técnica relevante, indicar que el documento técnico anterior está pendiente de revisión. | La vista previa y la descarga corresponden a la misma última versión válida, incluso después de una revisión fallida. |
| 7. Validación y entrega | Completar el README con instalación, configuración, indexación y arranque; desplegar y grabar el vídeo. | El proyecto puede ejecutarse desde una copia limpia, la URL desplegada funciona y el vídeo muestra el flujo descrito en la rúbrica. |

### Contenido de los documentos

| Documento | Campos |
| --- | --- |
| PRD | Introducción con finalidad y destinatarios; objetivos; tabla de casos de uso con ID, nombre, actor y descripción; historias con ID, título, ID del caso de uso, formulación «Como…, quiero…, para…» y criterios de aceptación; cuestiones pendientes. |
| Técnico | Contexto y restricciones; tecnologías con función, justificación y estado (confirmada o propuesta); criterios de desarrollo e integración; cuestiones pendientes y fuentes utilizadas. |

## Verificación de la rúbrica

| Criterio | Comprobación |
| --- | --- |
| 1–2. Conversación, contexto y revisiones | Empezar con «Quiero una aplicación de compraventa de pisos», responder varias aclaraciones y corregir un requisito. Verificar que se conserva el resto del trabajo y que el asistente no repite preguntas respondidas. |
| 3–4. Estructura y validación | Generar ambos documentos. Simular una salida inválida o un fallo del proveedor y comprobar que se informa del error sin perder el documento previo. |
| 5–6. Indexación y RAG selectivo | Indexar el corpus y elegir tecnologías que cubra. Verificar recuperación y fuentes durante la generación técnica, ausencia de consultas durante el chat y el PRD, y aviso al solicitar una tecnología sin cobertura. |
| 7–8. Descargas y reproducibilidad | Descargar ambos Markdown tras una revisión y compararlos con la vista previa. Repetir el flujo en la aplicación desplegada siguiendo el README. |
| 9–10. CSV opcional | Tras completar el flujo obligatorio, añadir una descarga CSV con una fila por historia que preserve ID, título, ID del caso de uso, enunciado y criterios de aceptación. Incluir un CSV de ejemplo y el mapeo de campos de Jira o evidencia de importación. |

## Entrega

- Enlace al repositorio de GitHub con el código y las instrucciones. Las credenciales se configuran fuera del repositorio.
- Enlace a la aplicación funcional en Streamlit Community Cloud o Hugging Face Spaces.
- Vídeo de hasta cinco minutos: explicar las cadenas, el historial y cuándo se consulta el RAG; demostrar en la aplicación desplegada la conversación, la generación de ambos documentos y su descarga.
- Si la entrega supera los 100 MB, añadir un enlace de OneDrive compartido con el profesorado y mantenerlo activo durante el periodo de evaluación.
