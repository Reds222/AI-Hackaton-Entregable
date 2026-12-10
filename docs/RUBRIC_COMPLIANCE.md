# Evidencia para la rúbrica

La rúbrica comunicada invalida una afirmación sustentada en una cita o evidencia inventada y asigna cero a un artículo sin revisión. Los desempates priorizan la trazabilidad y luego la calidad. En los ejemplos públicos se puede seguir la cadena desde la línea del manuscrito hasta el alcance, el artefacto y el veredicto.

| Criterio | Evidencia verificada | Límite |
| --- | --- | --- |
| Calidad científica · 30 | Cuatro comprobaciones en la demo, una de consistencia en el corpus real y regresiones reservadas de población, desenlace, unidad y método. | Cero análisis originales reproducidos en el corpus real. |
| Trazabilidad · 25 | Cada dossier conserva localizadores y artefactos verificables. `validate --input` cotejó 5 dossiers del concurso, 6 de la demo y 1 del piloto Gemini en evaluaciones independientes. | Los dossiers del concurso se conservan en privado. El alcance científico se indica por hallazgo. |
| Incertidumbre · 10 | El corpus registra ocho abstenciones. Los casos sintéticos incluyen un agrupamiento que impide aplicar un promedio bajo independencia y un insumo insuficiente. | Dos artículos quedaron sin afirmación principal extraíble en el modo local. |
| Velocidad · 10 | Métricas de pared y CPU por ejecución. El corpus offline registró 137,945 s de pared. | El tiempo de una corrida en esa máquina describe solo dicha ejecución. |
| Costo · 10 | Cero llamadas, cero tokens y USD 0 de API en las ejecuciones offline. La corrida Gemini del video registró 912 tokens de entrada y 408 de salida. | Costo monetario de cómputo y costo de API de Gemini sin cuantificar. |
| Reproducibilidad · 10 | Lockfile, CI, demo con validación desde un clon y pruebas locales con Docker. | Los datos reales requieren acceso por separado. |
| Claridad · 5 | README, guía de demo, evaluación, política de fuentes, fallo documentado, Writeup y guion. | Video y publicación en Kaggle dependen de acciones de entrega. |

[Evaluación medida](EVALUATION.md) · [Estado de la entrega](DELIVERY.md)
