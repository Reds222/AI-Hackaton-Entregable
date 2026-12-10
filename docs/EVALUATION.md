# Evaluación para AI Robotix Hackathon 2026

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

## Demostración, casos reservados y CI

| Ejecución | Principales / subafirmaciones | Comprobaciones | Perfiles | Verified / Contradicted / Cannot be assessed | Completos / parciales / fallidos |
| --- | ---: | ---: | ---: | ---: | ---: |
| Demo sintética pública | 7 / 2 | 4 | 4 | 3 / 1 / 5 | 0 / 6 / 0 |
| Casos sintéticos reservados | 9 / 1 | 4 | 7 | 4 / 0 / 6 | 0 / 9 / 1 |
| ZIP sintético reservado | 2 / 2 | 2 | 0 | 1 / 1 / 2 | 0 / 1 / 0 |

La discrepancia de la demo y el PDF correspondiente al caso fallido reservado son deliberados. Los casos reservados ejercitaron métodos distribuidos en varios archivos, nombres alternativos de columnas, conversión de metros a centímetros, poblaciones distintas y unidades sin documentar. Se validaron contra sus originales sintéticos.

El checkpoint inicial registró 20 pruebas aprobadas y 3 omitidas en GitHub Actions. Las 23 aprobadas fueron una ejecución local distinta con Docker. El checkpoint de entrega registró 43 aprobadas y 3 omitidas en su CI estándar. La ejecución local con imágenes Python y R de Docker habilitadas pasó las 46 pruebas.

| Modo / proveedor | Modelo devuelto | Llamadas y tokens | Costo |
| --- | --- | --- | --- |
| Offline | No aplica | 0 llamadas y 0 tokens | USD 0 de API. Cómputo sin tarifa configurada. |
| OpenAI | Sin ejecución autenticada para esta entrega | Sin medición real | Sin medición real. |

Quedan pendientes el piloto OpenAI de un artículo, el cotejo científico de esa salida y una evaluación con otros artículos reales desconocidos. Los casos sintéticos cubren regresiones concretas y los recuentos de la colección describen cobertura. Aún no se ha estimado la exactitud sobre artículos reales. [Reproducción pública](DEMO.md)
