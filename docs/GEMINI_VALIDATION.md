# Integración de Gemini y estado del piloto

`--mode gemini` usa la operación `generateContent` de Gemini Developer API con JSON estructurado. Reutiliza los contratos y las etapas de extracción, consolidación, planificación y comprobación de contexto. Si se configura un modelo de visión, también permite evaluar legibilidad. El código local aplica las comprobaciones científicas, valida las fuentes, determina el veredicto y genera el dossier.

La clave va en la cabecera de autenticación. Las trazas locales conservan el modelo solicitado y el `modelVersion` devuelto, el identificador de respuesta, uso de tokens y tiempo de cada intento. Se registran los tokens de pensamiento dentro del consumo de salida. El presupuesto se aplica por artículo y el adaptador Gemini no reintenta peticiones automáticamente. El costo queda desconocido cuando falta el uso o una tarifa aplicable al modelo devuelto. El nombre de un modelo por sí solo no asigna una tarifa de cero dólares a la ejecución.

## Verificación sin llamadas a Gemini

Usa tu gestor de secretos para inyectar la clave como `GEMINI_API_KEY` y configura `PAPER_AUDIT_MODEL_FAST=gemini-3.1-flash-lite` como variable del entorno. Si `PAPER_AUDIT_MODEL_REASONING` o `PAPER_AUDIT_MODEL_VISION` están configuradas para un proveedor distinto, quítalas del proceso Gemini o usa modelos Gemini compatibles. `.env.example` solo enumera los nombres.

```bash
uv sync --locked --python 3.12
uv run --frozen paper-audit doctor --config configs/pilot-gemini.yaml
uv run --frozen pytest -q tests/test_gemini.py tests/test_scientific_regressions.py \
  -k 'gemini or reserved_api_calls'
```

`doctor` muestra `gemini_key_configured` y `fast_model_configured` sin exponer la clave. La prueba científica usa respuestas simuladas y ejecuta un ROC AUC con puntajes sintéticos. La verificación local es independiente del acceso efectivo al servicio.

## Acceso gratuito y primer piloto

Google publica entrada y salida gratuitas para `gemini-3.1-flash-lite` en Free Tier. Comprueba el nivel del proyecto asociado a la clave y la cuota del modelo en Google AI Studio. [Precios](https://ai.google.dev/gemini-api/docs/pricing#gemini-3.1-flash-lite) · [Proyectos](https://aistudio.google.com/projects) · [Cuotas](https://aistudio.google.com/rate-limit)

El piloto usa un solo artículo sintético y una salida nueva. Google indica que el nivel gratuito puede usar datos para mejorar sus productos. [Condiciones](https://ai.google.dev/gemini-api/terms)

```bash
out="outputs/pilot-gemini-$(date +%Y%m%d-%H%M%S)"
review_status=0
uv run --frozen paper-audit review --mode gemini \
  --input examples/synthetic/01_devices --output "$out" \
  --config configs/pilot-gemini.yaml || review_status=$?
test "$review_status" -eq 2 &&
  uv run --frozen paper-audit validate \
    --input examples/synthetic/01_devices --output "$out"
```

La configuración reserva una llamada para comprobar la extracción en vivo. El código de salida `2` indica un dossier parcial. Comprueba en `collection.json` que la llamada tenga HTTP 200 y estado `completed`. El cotejo del dossier puede completarse aunque el proveedor falle. Las comprobaciones científicas de la [demo general](DEMO.md) corresponden a una ejecución offline independiente.

## Resultado del piloto del 10 de diciembre de 2026

`gemini-2.5-flash-lite` devolvió HTTP 404 en generación. El catálogo respondió HTTP 200. Una segunda corrida de extracción, con `gemini-3.1-flash-lite`, devolvió HTTP 200 y confirmó ese mismo modelo en `modelVersion`.

La corrida exitosa tardó 1,242 s de pared y usó 354 tokens de entrada y 198 de salida. El validador cotejó un dossier parcial contra la fuente original. El modelo seleccionó dos afirmaciones, ancladas en las líneas 5 y 9 del [manuscrito sintético](../examples/synthetic/01_devices/paper.md). El dossier registró dos abstenciones por insumos de reproducción insuficientes y dos por límite de llamadas para comprobar el contexto. Hubo cero cálculos científicos en esta corrida. El costo quedó sin cuantificar en `metrics.json` porque no se configuró una tarifa. [Comparación con las dos ejecuciones offline](EVALUATION.md)

## Prueba reproducible de extracción, contexto y cálculo

Desde la raíz del repositorio, con `GEMINI_API_KEY` y `PAPER_AUDIT_MODEL_FAST=gemini-3.1-flash-lite` en el entorno, ejecuta el siguiente bloque. El presupuesto es de tres llamadas y el único insumo es el [manuscrito sintético de dispositivos](../examples/synthetic/01_devices/paper.md).

```bash
out="outputs/demo-gemini-$(date +%Y%m%d-%H%M%S)"
review_status=0
uv run --frozen paper-audit review --mode gemini \
  --input examples/synthetic/01_devices --output "$out" \
  --config configs/demo-gemini.yaml || review_status=$?
test "$review_status" -eq 2 &&
  uv run --frozen paper-audit validate \
    --input examples/synthetic/01_devices --output "$out"
```

La corrida del 10 de diciembre de 2026 recibió dos respuestas HTTP 200 con `gemini-3.1-flash-lite`. La extracción identificó dos afirmaciones. La primera consulta de contexto confirmó que la proporción de la línea 5 se podía comparar. PaperAudit calculó `6 ÷ 10 × 100 = 60 %` y registró `Verified` para la consistencia aritmética de esa cifra. La segunda consulta de contexto agotó los 45 s de espera y dejó la proporción de la línea 9 como `Cannot be assessed` en esta corrida. Las afirmaciones principales se abstuvieron también para el alcance de reproducción.

El validador cotejó un dossier parcial con su fuente. La ejecución produjo 1 comprobación, 1 `Verified` y 3 `Cannot be assessed`. Tardó 49,154 s de pared, incluyendo el tiempo de espera. Las dos respuestas registraron 635 tokens de entrada y 299 de salida. La solicitud que agotó el tiempo quedó sin uso reportado y el costo de API figura como desconocido. En otra corrida, el contenido de las respuestas y la latencia pueden variar. [Demo offline de referencia](DEMO.md)

## Corrida grabada para la presentación

Con la misma configuración, una nueva corrida obtuvo **tres respuestas HTTP 200** de `gemini-3.1-flash-lite`. Una solicitud fue de extracción y dos fueron de comprobación de contexto. PaperAudit calculó `6 ÷ 10 × 100 = 60 %` para la proporción de la línea física 5. El dossier contiene **1 `Verified`** de alcance aritmético y **3 `Cannot be assessed`**. La proporción de la línea 9 quedó sin evaluar por una duda de comparabilidad. El validador cotejó el dossier parcial con la fuente sintética.

La corrida registró 912 tokens de entrada y 408 de salida, 8,686 s de revisión de la colección y costo de API sin cuantificar. El dossier imprime 8,616 s porque registra solo el intervalo del artículo. [Línea 5 del manuscrito](../examples/synthetic/01_devices/paper.md#L5) · [Dossier de Gemini](demo/gemini/01_devices/dossier.md) · [Artefacto del 60 %](demo/gemini/01_devices/checks/check-8e78f867d5ddb900ba59ff2c.json)
