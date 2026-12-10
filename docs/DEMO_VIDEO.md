# Guion de grabación para la entrega

Duración orientativa de 1 min 45 s. Graba la pantalla y la voz. Prepara el README público, la terminal de la demo offline, el [resultado del piloto Gemini](GEMINI_VALIDATION.md) y el [dossier sintético](demo/01_devices/dossier.md). Desde Windows, puedes grabar el navegador y la terminal del escritorio remoto de Codex Cloud.

| Tiempo | Qué mostrar | Qué decir |
| --- | --- | --- |
| 0–12 s | README y carpeta `examples/synthetic` | «PaperAudit revisa artículos científicos. Cada dossier enlaza una afirmación con su fuente exacta y, cuando hay un cálculo, con el artefacto que lo registró». |
| 12–32 s | Resultado registrado del piloto con Gemini, HTTP 200 y modelo devuelto | «En un piloto sobre un artículo sintético, Gemini 3.1 Flash-Lite respondió a una solicitud y extrajo dos afirmaciones. PaperAudit cotejó sus citas con el manuscrito. Este piloto se limitó a la extracción». |
| 32–61 s | Terminal con `review --mode offline`, estado, validación y dossier de dispositivos | «Ahora muestro la demo offline. El código 2 indica que los seis dossiers fueron parciales. El validador cotejó los seis con sus fuentes. En la línea 5 dice seis de diez. El cálculo da sesenta por ciento y el sistema marca Verified para esa proporción». |
| 61–83 s | Línea 9 y artefacto del 40 %, seguidos del caso agrupado | «En la línea 9, el manuscrito sintético dice veinticinco por ciento para dos de cinco. El cálculo devuelve cuarenta por ciento y el sistema registra la discrepancia. En el caso agrupado, PaperAudit se abstiene porque los identificadores se repiten». |
| 83–105 s | Tabla de las tres ejecuciones en la evaluación | «La demo offline ejecutó cuatro comprobaciones, con cero llamadas de API y una mediana de revisión de 0,565 segundos. En los cinco artículos del concurso hubo cinco dossiers parciales, una comprobación aritmética y cero reproducciones de análisis originales». |

## Antes y después de grabar

- Abre el [manuscrito en la línea 5](../examples/synthetic/01_devices/paper.md#L5), el [artefacto del 60 %](demo/01_devices/checks/check-8e78f867d5ddb900ba59ff2c.json) y el [artefacto del 40 %](demo/01_devices/checks/check-b9e763037721b2e2d43e4708.json). Si el dossier muestra el mismo texto dos veces, señala el alcance `internal_consistency` de la subafirmación aritmética. La afirmación principal tiene alcance `analysis_reproduction` y se abstiene.
- Si muestras la salida registrada de Gemini, identifícala como el piloto ya ejecutado. Si decides repetirlo en vivo, muestra el modelo, el estado HTTP y las cifras de esa nueva corrida. Para la demo offline, usa el [comando público](DEMO.md).
- Si muestras la [prueba de extracción y contexto](GEMINI_VALIDATION.md#prueba-reproducible-de-extracción-contexto-y-cálculo), puedes decir «Gemini confirmó el contexto de la línea 5. PaperAudit calculó 6 de 10 como 60 %. La segunda validación de contexto agotó el tiempo y produjo una abstención». Es una corrida distinta del piloto de una sola llamada descrito en el guion.
- Deja visibles solo la terminal y los archivos sintéticos. Exporta el video, comprueba que se lean los localizadores y que se oiga la voz. Sube el video según las reglas oficiales, comprueba el enlace sin iniciar sesión y pégalo en el [Writeup](KAGGLE_WRITEUP.md).

Estado del video para la entrega: pendiente de un enlace confirmado.
