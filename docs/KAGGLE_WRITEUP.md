# PaperAudit · dossiers científicos trazables

PaperAudit revisa carpetas de artículos científicos y genera un dossier en JSON, Markdown y HTML. Cada hallazgo conserva su alcance, su veredicto, el localizador de la fuente y, cuando hubo un cálculo, el artefacto ejecutado.

## Diseño

El inventario registra archivos y hashes. Los lectores conservan páginas físicas, líneas de texto y rangos de tablas. Los planes deben justificar el desenlace, la población, la columna, las unidades y el método antes de comparar. El motor separa la consistencia interna de la reproducción de un análisis. Cuando la evidencia no permite ejecutar una comprobación pertinente, registra la abstención y su causa. Los perfiles de datos se contabilizan aparte. El comando `validate --input` coteja localizadores y artefactos con los insumos originales.

## Resultados del concurso

Ejecutamos los cinco artículos en modo offline y cotejamos los cinco dossiers contra sus fuentes. Las cinco revisiones fueron parciales, sin fallos de artículo. Identificamos 8 afirmaciones principales y 1 subafirmación. Ejecutamos 1 comprobación científica y 28 perfiles. Los veredictos fueron 1 `Verified`, 0 `Contradicted` y 8 `Cannot be assessed`.

En Parsons, el cálculo de la página física 4 dio 12,0805… % para 18 de 149, compatible con el 12 % al redondear. El veredicto se limita a la consistencia interna. Se reprodujeron cero análisis originales. Las ocho abstenciones registraron que el material inspeccionado no sustentaba un análisis ejecutable del desenlace. En Cohen y Strittmatter, la extracción y selección local no dejaron una afirmación principal utilizable.

La revisión del corpus tardó 137,945 s de pared y consumió 135,443 s de CPU. Registró 0 llamadas, 0 tokens y USD 0 de API. El costo monetario de cómputo es desconocido.

## Integración con Gemini

En un piloto separado sobre un artículo sintético, `gemini-3.1-flash-lite` respondió a una solicitud de extracción y seleccionó dos afirmaciones con citas que se cotejaron contra la fuente. Gemini reportó 354 tokens de entrada y 198 de salida. El dossier quedó parcial. PaperAudit registró cuatro abstenciones por insumos insuficientes para reproducir el análisis o por el límite de llamadas para comprobar el contexto. Las comprobaciones científicas y los resultados de la demo descritos abajo corresponden al modo offline.

## Demostración pública

Desde un clon limpio, la demo offline generó 6 dossiers parciales y validó los 6 contra fuentes sintéticas. Hubo 4 comprobaciones, 4 perfiles, 3 verificaciones, 1 contradicción deliberada y 5 abstenciones. El dossier de dispositivos documenta 6 de 10 → 60 % y 2 de 5 → 40 %, frente al 25 % deliberado. El caso agrupado se abstiene porque los identificadores se repiten y el método requiere observaciones independientes. Los materiales del concurso siguen en el repositorio privado. La distribución de código, pruebas y muestras sintéticas tiene un historial nuevo e independiente.

En una ejecución temprana, un cálculo válido se perdió del dossier por una discrepancia entre la escritura y lectura del artefacto. Corregimos el contrato y volvimos a ejecutar y validar la demo. La versión con Gemini pasó 53 pruebas locales con Docker. La evidencia disponible describe cobertura y regresiones concretas. Queda pendiente una evaluación con artículos reales desconocidos.

[Código y README](https://github.com/Reds222/AI-Hackaton-Entregable) · [Comandos reproducibles](https://github.com/Reds222/AI-Hackaton-Entregable/blob/main/docs/DEMO.md) · [Dossier sintético](https://github.com/Reds222/AI-Hackaton-Entregable/blob/main/docs/demo/01_devices/dossier.md) · [Resultados y costos](https://github.com/Reds222/AI-Hackaton-Entregable/blob/main/docs/EVALUATION.md) · [Piloto Gemini](https://github.com/Reds222/AI-Hackaton-Entregable/blob/main/docs/GEMINI_VALIDATION.md) · [Fallo observado](https://github.com/Reds222/AI-Hackaton-Entregable/blob/main/docs/FAILURE.md)

**Video de demostración** — pendiente de grabación y publicación.
