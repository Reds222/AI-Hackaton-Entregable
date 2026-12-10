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
