# PaperAudit

PaperAudit revisa carpetas de artículos científicos y genera dossiers en JSON, Markdown y HTML. Cada hallazgo enlaza la afirmación, la ubicación exacta de la fuente, el alcance de la comprobación y, cuando hubo cálculo, su artefacto ejecutado.

Versión para AI Robotix Hackathon 2026. El repositorio público incluye código, pruebas, configuración y ejemplos íntegramente sintéticos. El corpus del concurso se mantuvo en el repositorio privado.

## Instalación y demostración

En Linux o WSL2, instala [uv](https://docs.astral.sh/uv/). Desde un clon de este repositorio ejecuta:

```bash
uv sync --locked --python 3.12
uv run --frozen paper-audit doctor --config configs/default.yaml

out=outputs/hackathon-demo
review_status=0
uv run --frozen paper-audit review --mode offline \
  --input examples/synthetic --output "$out" \
  --config configs/default.yaml || review_status=$?
test "$review_status" -eq 2 &&
  uv run --frozen paper-audit validate --input examples/synthetic --output "$out"
```

Usa una carpeta de salida nueva si repites la revisión. En la demo se generaron seis dossiers parciales y la validación cotejó los seis con sus fuentes. El programa ejecutó cuatro comprobaciones científicas y cuatro perfiles de datos. Registró tres `Verified`, un `Contradicted` deliberado y cinco `Cannot be assessed`. La demo funciona sin credenciales, Tesseract ni Docker. [Instrucciones y resultados](docs/DEMO.md) · [Dossier y cálculos sintéticos](docs/demo/01_devices/dossier.md)

| Código de revisión | Significado |
| --- | --- |
| 0 | Todos los dossiers de revisión completos |
| 1 | Error de ejecución o validación |
| 2 | Dossiers parciales sin fallo de artículo |
| 3 | Uno o más artículos fallidos, con diagnóstico |

## Funcionamiento

1. La CLI inventaría archivos y registra hashes y procedencia. Los lectores guardan páginas y coordenadas PDF, líneas físicas y rangos de hojas.
2. La extracción selecciona afirmaciones; la planificación reúne evidencia para el desenlace, la población, la columna, la unidad y el diseño.
3. Las herramientas ejecutan comprobaciones cuando los requisitos están sustentados. Los perfiles describen datos disponibles. Los dossiers distinguen consistencia interna, reproducción de análisis y evidencia insuficiente.
4. El comando `validate --input` vuelve a leer los originales y verifica localizadores y artefactos. Las mediciones de tiempo, uso de API y costo quedan separadas de los hallazgos.

Se admiten carpetas, colecciones anidadas y ZIP locales. Los lectores cubren PDF, texto, CSV/TSV, XLS/XLSX y ciertos objetos de R. Tesseract y Docker son opcionales para OCR y tareas aisladas. La ejecución externa y las descargas están desactivadas en la configuración de la demo. Los recálculos admitidos incluyen proporciones, descriptivos, OLS, Welch, ajuste Benjamini–Hochberg y ROC AUC sobre puntajes suministrados. Los métodos especializados requieren insumos suficientes y un método compatible.

Los resultados quedan en `collection.json`, `metrics.json`, `metrics.csv` y `papers/<paper_id>/dossier.{json,md,html}`. Cada dossier conserva el manifiesto y la evidencia utilizada. Los resultados de los cálculos se guardan en `papers/<paper_id>/checks/`.

## Uso con materiales propios

Sustituye `--input` por una carpeta o ZIP al que tengas derecho de acceso. Conserva fuentes y salidas privadas fuera de Git. `configs/default.yaml` usa el modo local. El modo `openai` requiere `OPENAI_API_KEY` y un modelo compatible en `PAPER_AUDIT_MODEL_FAST` o `PAPER_AUDIT_MODEL_REASONING`. Exporta las variables mediante tu gestor de secretos. `.env.example` enumera los nombres y la aplicación lee el entorno del proceso. Activa el modo OpenAI solo con materiales autorizados para ese tratamiento. La validación científica con el proveedor real queda pendiente.

El modo `gemini` usa `GEMINI_API_KEY` y un identificador de modelo Gemini en `PAPER_AUDIT_MODEL_FAST`. [Configuración y piloto](docs/GEMINI_VALIDATION.md)

## Evaluación y pruebas

En el corpus de cinco artículos se generaron y validaron cinco dossiers parciales. Hubo una comprobación de consistencia interna, 28 perfiles y ocho abstenciones. La ejecución tardó 137,945 s, con cero llamadas, cero tokens y USD 0 de API. El costo monetario de cómputo es desconocido. [Evaluación y límites por artículo](docs/EVALUATION.md)

```bash
uv run --frozen ruff check .
uv run --frozen ruff format --check .
uv run --frozen pytest
```

[Arquitectura](docs/ARCHITECTURE.md) · [Política de fuentes](docs/SOURCES.md) · [Fallo observado](docs/FAILURE.md) · [Atribuciones](docs/ATTRIBUTIONS.md) · [Rúbrica](docs/RUBRIC_COMPLIANCE.md) · [Writeup de Kaggle](docs/KAGGLE_WRITEUP.md) · [Entrega y enlaces](docs/DELIVERY.md)
