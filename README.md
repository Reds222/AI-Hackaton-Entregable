# PaperAudit

PaperAudit revisa carpetas de artículos científicos y genera dossiers en JSON, Markdown y HTML. Cada hallazgo enlaza la afirmación, la ubicación exacta de la fuente, el alcance de la comprobación y, cuando hubo cálculo, su artefacto ejecutado.

Versión para AI Robotix Hackathon 2026. El repositorio público incluye código, pruebas, configuración y ejemplos íntegramente sintéticos. El corpus del concurso se conserva en el repositorio privado. [Guion de presentación](docs/DEMO_VIDEO.md) · [Writeup de Kaggle](docs/KAGGLE_WRITEUP.md)

## Instalación y demostración

Ejecuta desde una terminal Linux con `uv`. Si usas Windows, abre una terminal Linux remota, por ejemplo en Codex Cloud, o usa WSL2. Desde un clon de este repositorio ejecuta los comandos siguientes. [Instalación de uv](https://docs.astral.sh/uv/)

```bash
uv sync --locked --python 3.12
uv run --frozen paper-audit doctor --config configs/default.yaml

out="outputs/hackathon-demo-$(date +%Y%m%d-%H%M%S)"
review_status=0
uv run --frozen paper-audit review --mode offline \
  --input examples/synthetic --output "$out" \
  --config configs/default.yaml || review_status=$?
test "$review_status" -eq 2 &&
  uv run --frozen paper-audit validate --input examples/synthetic --output "$out"
```

La demo offline generó seis dossiers parciales y el validador cotejó los seis con sus fuentes. El programa ejecutó cuatro comprobaciones científicas y cuatro perfiles de datos. Registró tres `Verified`, un `Contradicted` deliberado y cinco `Cannot be assessed`. La demo se ejecuta en CPU y con la configuración offline. [Instrucciones y resultados](docs/DEMO.md) · [Dossier y cálculos sintéticos](docs/demo/01_devices/dossier.md)

| Código de revisión | Significado |
| --- | --- |
| 0 | Todos los dossiers de revisión completos |
| 1 | Error de ejecución o validación |
| 2 | Dossiers parciales sin fallo de artículo |
| 3 | Uno o más artículos fallidos, con diagnóstico |

## Funcionamiento

1. La CLI inventaría archivos y registra hashes y procedencia. Los lectores guardan páginas y coordenadas PDF, líneas físicas y rangos de hojas.
2. La extracción selecciona afirmaciones. La planificación reúne evidencia para el desenlace, la población, la columna, la unidad y el diseño.
3. Las herramientas ejecutan comprobaciones cuando los requisitos están sustentados. Los perfiles describen datos disponibles. Los dossiers distinguen consistencia interna, reproducción de análisis y evidencia insuficiente.
4. El comando `validate --input` vuelve a leer los originales y coteja localizadores y artefactos. El alcance científico se expresa en el hallazgo de cada afirmación. Las mediciones de tiempo, uso de API y costo quedan separadas de los hallazgos.

Se admiten carpetas, colecciones anidadas y ZIP locales. Los lectores cubren PDF, texto, CSV/TSV, XLS/XLSX y ciertos objetos de R. Tesseract y Docker son opcionales para OCR y tareas aisladas. La ejecución externa y las descargas están desactivadas en la configuración de la demo. Los recálculos admitidos incluyen proporciones, descriptivos, OLS, Welch, ajuste Benjamini–Hochberg y ROC AUC sobre puntajes suministrados. Los métodos especializados requieren insumos suficientes y un método compatible.

Los resultados quedan en `collection.json`, `metrics.json`, `metrics.csv` y `papers/<paper_id>/dossier.{json,md,html}`. Cada dossier conserva el manifiesto y la evidencia utilizada. Los resultados de los cálculos se guardan en `papers/<paper_id>/checks/`.

## Uso con materiales propios

Sustituye `--input` por una carpeta o ZIP al que tengas derecho de acceso. Conserva fuentes y salidas privadas fuera de Git. `configs/default.yaml` usa el modo local. Los modos `openai` y `gemini` requieren su clave y un modelo compatible en `PAPER_AUDIT_MODEL_FAST` o `PAPER_AUDIT_MODEL_REASONING`. `.env.example` enumera las variables. Usa un gestor de secretos y envía al proveedor solo materiales autorizados para ese tratamiento.

En la corrida grabada, `gemini-3.1-flash-lite` respondió a las tres llamadas de extracción y contexto sobre un artículo sintético. PaperAudit verificó la consistencia aritmética de la proporción `6 de 10 = 60 %`, conservó tres abstenciones y cotejó el dossier parcial con su fuente. [Configuración y resultados de Gemini](docs/GEMINI_VALIDATION.md) · [Dossier de la corrida grabada](docs/demo/gemini/01_devices/dossier.md)

## Evaluación y pruebas

| Ejecución | Dossiers cotejados | Resultado | Tiempo y uso de API |
| --- | --- | --- | --- |
| Video, Gemini sobre un artículo sintético | 1 parcial | 1 proporción verificada (`6 de 10 = 60 %`) y 3 abstenciones | 8,686 s de revisión, 3 respuestas HTTP 200 y 1.320 tokens reportados |
| Demo offline sobre seis artículos sintéticos | 6 parciales | 4 comprobaciones, con 3 verificaciones y 1 contradicción deliberada | Mediana de revisión de 0,565 s, 0 llamadas y USD 0 de API |
| Colección del concurso, revisión histórica offline | 5 parciales | 1 comprobación de consistencia aritmética, 28 perfiles, 8 abstenciones y 0 análisis originales reproducidos | 137,945 s, 0 llamadas y USD 0 de API |

El costo monetario del cómputo y el costo de API de la corrida Gemini quedaron sin cuantificar. La evaluación de Gemini sobre los artículos del concurso queda pendiente. [Método, cifras y resultados por artículo](docs/EVALUATION.md)

```bash
uv run --frozen ruff check .
uv run --frozen ruff format --check .
uv run --frozen pytest
```

[Arquitectura](docs/ARCHITECTURE.md) · [Política de fuentes](docs/SOURCES.md) · [Fallo observado](docs/FAILURE.md) · [Atribuciones](docs/ATTRIBUTIONS.md) · [Rúbrica](docs/RUBRIC_COMPLIANCE.md) · [Writeup de Kaggle](docs/KAGGLE_WRITEUP.md) · [Entrega y enlaces](docs/DELIVERY.md)
