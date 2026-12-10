# Guion definitivo de PaperAudit

Graba la pantalla y la voz en una toma de unos 105 segundos. Abre de antemano la terminal en el repositorio público, el manuscrito sintético de dispositivos, el HTML local de dispositivos y del caso agrupado, y `metrics.csv`. Ejecuta antes la instalación indicada en la [guía de demo](DEMO.md). Para la toma, elige una carpeta de salida nueva en el comando de revisión.

| Tiempo | Pantalla | Narración |
| --- | --- | --- |
| 0–12 s | README público y carpeta `examples/synthetic` | «PaperAudit convierte una carpeta de artículo en un dossier auditable. Todos los insumos de esta demo son sintéticos». |
| 12–32 s | Terminal con `review --mode offline`, el código 2 y `validate --input` | «Generamos seis dossiers parciales. El código 2 indica cobertura parcial. La validación relee los insumos y coteja los seis dossiers». |
| 32–55 s | Dossier de dispositivos, fuente en línea 5 y JSON del cálculo | «El texto informa seis de diez. La herramienta calcula sesenta por ciento. El veredicto Verified corresponde a la consistencia aritmética de esa cifra. Aquí están su fuente y el cálculo ejecutado». |
| 55–68 s | Línea 9 y segundo artefacto JSON | «Dos de cinco son cuarenta por ciento. El manuscrito sintético informa veinticinco. La discrepancia se introdujo en la muestra y el dossier la marca Contradicted». |
| 68–85 s | Dossier agrupado y CSV | «Aquí hay identificadores repetidos. El método requiere observaciones independientes. El dossier se abstiene y registra el motivo y su evidencia». |
| 85–105 s | `metrics.csv` y tabla agregada de evaluación | «Esta demo ejecuta cuatro comprobaciones y registra cero llamadas, cero tokens y cero dólares de API. No tenemos una tarifa para estimar el cómputo. En el corpus real hubo cinco dossiers parciales y una comprobación aritmética. La evaluación científica con OpenAI queda pendiente». |

## Grabación y enlace

1. Amplía el texto de la terminal y oculta notificaciones. Deja visibles solo las ventanas de la demo pública.
2. Inicia la captura de pantalla y del micrófono. Ejecuta la demo y sigue el guion. Exporta en MP4 y revisa que el audio y los localizadores se lean.
3. Sube el video con acceso para evaluadores según las reglas de Kaggle. Comprueba el enlace sin iniciar sesión y pégalo en el Writeup.

Para mostrar la integración Gemini, abre el [resultado del piloto](GEMINI_VALIDATION.md) y señala la respuesta HTTP 200 y las dos extracciones cotejadas con el manuscrito sintético. Las comprobaciones aritméticas que se muestran en el guion corresponden a la demo offline.

Estado actual del video: pendiente de grabación y publicación.
