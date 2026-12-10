# Evidencia para la rúbrica

| Criterio | Evidencia verificada | Límite |
| --- | --- | --- |
| Calidad científica · 30 | Cuatro comprobaciones en la demo, una de consistencia en el corpus real y regresiones reservadas de población, desenlace, unidad y método. | Cero análisis originales reproducidos en el corpus real. |
| Trazabilidad · 25 | Cada dossier conserva localizadores y artefactos verificables. `validate --input` cotejó los cinco dossiers reales y los seis sintéticos con sus fuentes. | Los dossiers del concurso se conservan en privado. |
| Incertidumbre · 10 | El corpus registra ocho abstenciones. Los casos sintéticos incluyen un agrupamiento que impide aplicar un promedio bajo independencia y un insumo insuficiente. | Dos artículos quedaron sin afirmación principal extraíble en el modo local. |
| Velocidad · 10 | Métricas de pared y CPU por ejecución. El corpus offline registró 137,945 s de pared. | El tiempo de una corrida en esa máquina describe solo dicha ejecución. |
| Costo · 10 | Cero llamadas, cero tokens y USD 0 de API en las ejecuciones offline. | Costo monetario de cómputo desconocido. OpenAI pendiente de medición. |
| Reproducibilidad · 10 | Lockfile, CI, demo con validación desde un clon y pruebas locales con Docker. | Los datos reales requieren acceso por separado. |
| Claridad · 5 | README, guía de demo, evaluación, política de fuentes, fallo documentado, Writeup y guion. | Video y publicación en Kaggle dependen de acciones de entrega. |

[Evaluación medida](EVALUATION.md) · [Estado de la entrega](DELIVERY.md)
