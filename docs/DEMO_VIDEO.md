# Guion de grabación para la entrega

Duración orientativa de 1 min 40 s. Graba la pantalla y la voz. Prepara el README, el [dossier de la corrida con Gemini](demo/gemini/01_devices/dossier.md) y el [manuscrito en la línea 5](../examples/synthetic/01_devices/paper.md#L5). Desde Windows, puedes grabar el navegador y la terminal del escritorio remoto de Codex Cloud.

| Tiempo | Qué mostrar | Qué decir |
| --- | --- | --- |
| 0–12 s | README y carpeta `examples/synthetic` | «PaperAudit revisa artículos científicos. Cada hallazgo enlaza la afirmación con su fuente exacta y, cuando hay un cálculo, muestra el resultado que sustenta el veredicto». |
| 12–30 s | Terminal con las tres respuestas HTTP 200 y el modelo devuelto | «Aquí muestro una corrida guardada sobre un artículo sintético. Gemini 3.1 Flash-Lite respondió a las tres solicitudes. La primera extrajo dos afirmaciones y las otras dos revisaron sus contextos». |
| 30–60 s | Línea 5, sección `Verified` del dossier y artefacto JSON | «La línea 5 dice que respondieron seis de diez instrumentos. Gemini confirmó el contexto de la comparación y PaperAudit ejecutó el cálculo y obtuvo sesenta por ciento al dividir seis entre diez. El dossier marca Verified para esa proporción, cita la línea 5 y enlaza el artefacto con los operandos y el resultado». |
| 60–80 s | Sección `Cannot be assessed` para la proporción de la línea 9 | «Para la cifra de la línea 9, la revisión de contexto detectó un problema de comparabilidad. PaperAudit conservó la cita y marcó Cannot be assessed». |
| 80–100 s | Resumen de la validación y métricas de la colección de un artículo | «Esta corrida tomó 8,69 segundos y registró 912 tokens de entrada y 408 de salida. PaperAudit cotejó un dossier parcial contra su fuente. El resultado fue una proporción verificada y tres abstenciones». |

## Antes y después de grabar

- Abre el [manuscrito en la línea 5](../examples/synthetic/01_devices/paper.md#L5), el [dossier de Gemini](demo/gemini/01_devices/dossier.md) y el [artefacto del 60 %](demo/gemini/01_devices/checks/check-8e78f867d5ddb900ba59ff2c.json). Si el dossier muestra el mismo texto dos veces, señala el alcance `internal_consistency` de la subafirmación aritmética. La afirmación principal tiene alcance `analysis_reproduction` y se abstiene.
- Presenta la salida en pantalla como una corrida guardada. Si repites la prueba, usa las cifras y veredictos de la nueva corrida. [Comando reproducible y mediciones](GEMINI_VALIDATION.md)
- Si añades el ejemplo del 40 %, identifícalo como una comprobación de la [demo offline](DEMO.md). La corrida Gemini del video se abstuvo en esa segunda proporción.
- Deja visibles solo la terminal y los archivos sintéticos. Exporta el video y comprueba que se lean los localizadores y se oiga la voz. Sube el video, verifica el acceso sin iniciar sesión y pega el enlace en el [Writeup](KAGGLE_WRITEUP.md).

Estado del video para la entrega: pendiente de un enlace confirmado.
