# Evaluación para AI Robotix Hackathon 2026

## Ejecuciones independientes

| Ejecución | Dossiers cotejados | Comprobaciones científicas | Uso de API |
| --- | ---: | ---: | --- |
| Colección del concurso, offline | 5 de 5, todos parciales | 1 comprobación aritmética | 0 llamadas, 0 tokens, USD 0 |
| Demo pública con entradas sintéticas, offline | 6 de 6, todos parciales | 4 comprobaciones | 0 llamadas, 0 tokens, USD 0 |
| Piloto de extracción Gemini, sintético | 1 de 1, parcial | 0 comprobaciones | 1 respuesta, 354 tokens de entrada y 198 de salida |
| Prueba de extracción y contexto Gemini, sintética | 1 de 1, parcial | 1 comprobación aritmética | 2 de 3 respuestas, 635 tokens de entrada y 299 de salida reportados |
| Corrida del video, Gemini sobre el artículo sintético de dispositivos | 1 de 1, parcial | 1 comprobación aritmética | 3 de 3 respuestas, 912 tokens de entrada y 408 de salida |

`validate --input` coteja los dossiers con las fuentes y comprueba los artefactos de ejecución. El estado del dossier indica la cobertura de la revisión y el veredicto se limita a la afirmación y al alcance indicados. Una cita localizada y cotejada puede acompañar una abstención científica.

## Colección del concurso

Ejecución offline `run-7ca560859b6240fc90128d8c697dd8d3` del código científico `33d30939926a565bb7b17bd28e34b4473ce6a355` del repositorio privado. Cinco artículos, cinco dossiers parciales, cero completos y cero fallidos. La revisión devolvió 2; los cinco dossiers se cotejaron mediante `validate --input` con sus fuentes originales. Los dossiers y el corpus se conservan en privado.

| Artículo | Candidatos | Principales / subafirmaciones | Comprobaciones | Perfiles | Verified / Contradicted / Cannot be assessed | Pared, s |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Meigs 2008 | 216 | 1 / 0 | 0 | 2 | 0 / 0 / 1 | 1,835 |
| Cohen 2018 | 16 | 0 / 0 | 0 | 1 | 0 / 0 / 0 | 3,285 |
| Strittmatter 1993 | 13 | 0 / 0 | 0 | 2 | 0 / 0 / 0 | 1,170 |
| Parsons 2008 | 199 | 2 / 1 | 1 | 5 | 1 / 0 / 2 | 65,152 |
| Mathys 2019 | 662 | 5 / 0 | 0 | 18 | 0 / 0 / 5 | 65,744 |
| Colección | 1106 | 8 / 1 | 1 | 28 | 1 / 0 / 8 | 137,945 |

El único cálculo sobre artículos reales comprobó un porcentaje de Parsons en la página física 4. El cálculo `18 ÷ 149 × 100 = 12,0805… %` coincide con el 12 % al redondear. El alcance fue consistencia interna. Se reprodujeron cero análisis originales. En Meigs, Parsons y Mathys las ocho abstenciones registran que los insumos inspeccionados no sustentaban un análisis ejecutable del desenlace. En Cohen y Strittmatter el modo local no recuperó una afirmación principal utilizable. Estos resultados describen la cobertura de la auditoría.

La ejecución tuvo 135,443 s de CPU, cero ejecuciones de código de terceros, cero llamadas, cero tokens y USD 0 de API. El costo monetario de cómputo es desconocido. Las comparaciones de este informe describen esa ejecución histórica; la demo pública y el CI se repitieron con el checkpoint más reciente.

## Demostración y casos sintéticos reservados

| Ejecución | Principales / subafirmaciones | Comprobaciones | Perfiles | Verified / Contradicted / Cannot be assessed | Completos / parciales / fallidos |
| --- | ---: | ---: | ---: | ---: | ---: |
| Demo sintética pública | 7 / 2 | 4 | 4 | 3 / 1 / 5 | 0 / 6 / 0 |
| Casos sintéticos reservados | 9 / 1 | 4 | 7 | 4 / 0 / 6 | 0 / 9 / 1 |
| ZIP sintético reservado | 2 / 2 | 2 | 0 | 1 / 1 / 2 | 0 / 1 / 0 |

La discrepancia de la demo y el PDF correspondiente al caso fallido reservado son deliberados. Los casos reservados ejercitaron métodos distribuidos en varios archivos, nombres alternativos de columnas, conversión de metros a centímetros, poblaciones distintas y unidades sin documentar. Se validaron contra sus originales sintéticos.

Tres corridas de la demo offline desde un clon público con Python 3.12.14 tuvieron una mediana de pared de 0,565 s, una mediana de CPU de 0,512 s y un máximo de memoria RSS de 184 MiB. El tiempo de pared de la revisión fue de 0,465 a 1,516 s. Estas mediciones corresponden al comando `review`. La instalación y la validación posterior tienen pasos separados. [Comandos y evidencia trazable](DEMO.md)

## Pruebas en vivo con Gemini

El servicio devolvió `gemini-3.1-flash-lite` con HTTP 200. El piloto tardó 1,242 s de pared, identificó dos afirmaciones principales con dos subafirmaciones y registró cuatro abstenciones. El presupuesto de una llamada se destinó a la extracción. `metrics.json` registra el costo de API como desconocido por falta de una tarifa configurada. [Procedimiento, citas y límites del piloto](GEMINI_VALIDATION.md)

La prueba con contexto, ejecutada por separado sobre el mismo artículo sintético, obtuvo dos respuestas HTTP 200. Al confirmar el contexto de la línea 5, PaperAudit calculó 6 de 10 como 60 % y registró `Verified` para la consistencia interna. La tercera llamada agotó el tiempo de espera. El dossier cotejado conservó tres abstenciones y la corrida tardó 49,154 s de pared. El costo sigue sin cuantificar. [Comandos y detalle de las pruebas](GEMINI_VALIDATION.md)

En la corrida posterior del video, las tres solicitudes obtuvieron HTTP 200 de `gemini-3.1-flash-lite`. La extracción ubicó dos afirmaciones. PaperAudit recalculó el 60 % de la línea 5 y conservó tres abstenciones. En la línea 9 hubo una duda de comparabilidad señalada por el modelo. El tiempo de la revisión de la colección de un artículo fue de 8,686 s de pared y el tiempo del artículo que imprime el dossier fue de 8,616 s. El costo de API y el de cómputo figuran como desconocidos. [Dossier de la corrida del video](demo/gemini/01_devices/dossier.md) · [Artefacto del cálculo](demo/gemini/01_devices/checks/check-8e78f867d5ddb900ba59ff2c.json)

## Pruebas automatizadas

| Versión | Local con Docker | GitHub Actions estándar |
| --- | ---: | ---: |
| Checkpoint inicial | 23 aprobadas | 20 aprobadas, 3 omitidas |
| Primer checkpoint de entrega | 46 aprobadas | 43 aprobadas, 3 omitidas |
| Integración Gemini | 53 aprobadas | 50 aprobadas, 3 omitidas |

La diferencia en la versión Gemini corresponde a pruebas de contenedor que se ejecutaron localmente con imágenes de Python y R. [CI de la integración](https://github.com/Reds222/AI-Hackaton-Entregable/actions/runs/48460881482)

Quedan pendientes una revisión real con OpenAI, una evaluación científica con Gemini sobre el corpus y una evaluación con otros artículos reales desconocidos. Los casos sintéticos cubren regresiones concretas. Aún no se ha estimado la exactitud sobre artículos reales.
