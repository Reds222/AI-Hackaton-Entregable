# Arquitectura

1. `inputs` detecta unidades de revisión e inventaría originales con SHA‑256. Prioriza `paper.pdf`, luego convenciones de manuscrito y un PDF inequívoco. Una carpeta sin primaria retenida produce un diagnóstico.
2. `readers` extrae evidencias estructuradas. Los tipos de localizador se validan con Pydantic. Las tablas completas admitidas viven durante la revisión de un artículo; el proveedor solo recibe extractos y descriptores, nunca un libro completo.
3. `planning` separa afirmaciones originales de subafirmaciones localizadas. Reconoce expresiones numéricas explícitas o valida enlaces metodológicos propuestos por OpenAI o Gemini. Las propuestas del proveedor deben citar identificadores registrados y texto literal. El modo local usa reglas observables. Los modos de proveedor requieren credenciales explícitas.
4. `science` ejecuta herramientas permitidas y aplica una regla declarada de redondeo decimal. Los perfiles de datos se reportan como tales. `sandbox` ejecuta código autorizado de Python/R solo con opt-in y una imagen local aprobada por el operador.
5. `validation` liga manifiesto, localizador, texto, plan, valor y artefacto de ejecución. Aplica controles de semántica y alcance, incluyendo la comparación delimitada como subafirmación cuando solo hay aritmética. La replay valida la misma lectura sobre los archivos de entrada. Los fallos operativos y la información insuficiente conservan estados distintos de una incompatibilidad demostrada.
6. `reports` renderiza Markdown y HTML escapado desde el JSON validado. `pipeline` aísla los errores recuperables por artículo, identifica resultados por ejecución y artículo, conserva checkpoints y exporta métricas. SQLite es un índice local reconstruible mediante una ejecución.

## Aislamiento

El ejecutor Docker requiere `execute_code: true` y `docker_image` en la configuración. Acepta solo el socket local, usa el ID de contenido de una imagen presente y no descarga imágenes en la revisión. Invoca el punto de entrada documentado con un intérprete sin shell, usuario 65534, montaje de solo lectura y un `tmpfs` separado para trabajo y salida. Limita CPU, memoria, procesos, tamaño de archivos, bytes capturados y tiempo de pared. La red y las capacidades están deshabilitadas y el ambiente del proveedor no se transmite. Los artefactos del ejecutor incluyen comando, imagen, código de salida y stdout/stderr acotados. Los archivos temporales creados por el código en el contenedor son efímeros. Un script exitoso requiere validación científica adicional para reclamar reproducción. Construir las dependencias necesarias en la imagen controlada antes de procesar código.

R se intenta primero mediante pyreadr. Para objetos compatibles fuera de ese lector se puede indicar `r_image` con `Rscript` instalado. El adaptador empaquetado corre en el mismo contenedor restringido y emite un protocolo tabular acotado. Los nombres y dimensiones se conservan. Las estructuras no admitidas siguen requiriendo datos exportados o un adaptador específico autorizado.

## Controles y límites

Los umbrales de bytes, filas, páginas, gráficos PDF y llamadas están declarados. Un rango mayor al presupuesto se perfila solo cuando se puede inspeccionar completo. Antes de comparar se exige equivalencia en origen, variable, estrategia, unidad y población según el método. Los intervalos, réplicas agrupadas, resultados transcritos y poblaciones vecinas tienen controles propios.

Una escritura atómica conserva cada dossier publicado en disco. Un bloqueo local impide dos escritores en el mismo directorio. Los checkpoints completos o parciales válidos se reusan con entradas/configuración idénticas. Una nueva transcripción de IA puede variar aun usando los mismos parámetros; si se configura un alias mutable queda esa limitación.

El resumen evidencia archivos compartidos por SHA‑256. La presencia del mismo archivo no acredita equivalencia de cohortes o diseños. La revisión conservadora evita declarar conflictos entre artículos si no están demostradas esas equivalencias.
