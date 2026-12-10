# Demo sintética reproducible

Desde un checkout nuevo en Linux o WSL2, con `git` y `uv` instalados. El paquete `paperaudit-public.bundle` permite clonar el código antes de publicar el repositorio:

```bash
git clone --branch main paperaudit-public.bundle PaperAudit
cd PaperAudit
uv sync --locked --python 3.12
out=outputs/hackathon-demo
review_status=0
uv run --frozen paper-audit review --mode offline \
  --input examples/synthetic --output "$out" \
  --config configs/default.yaml || review_status=$?
printf 'review_exit=%s\n' "$review_status"
test "$review_status" -eq 2 &&
  uv run --frozen paper-audit validate --input examples/synthetic --output "$out"
```

La ejecución de referencia produjo este resultado. La CLI también imprime la ruta local de salida en la primera línea.

```text
6/6 dossiers · {'complete': 0, 'partial': 6, 'failed': 0}
review_exit=2
Validated 6 dossiers against original sources
```

Extrae el resumen de las salidas guardadas en esa misma sesión:

```bash
uv run --frozen python - "$out/collection.json" <<'PY'
import json
import sys

with open(sys.argv[1], encoding="utf-8") as report:
    collection = json.load(report)
for field in ("coverage", "states", "verdicts"):
    print(field, collection[field])
for field in ("wall_seconds", "cpu_seconds", "api_usage", "api_cost", "compute_cost"):
    print(field, collection["metrics"][field])
PY
```

La demo registró 7 afirmaciones principales, 2 subafirmaciones, 4 comprobaciones científicas, 4 perfiles y 0 ejecuciones de código de terceros. Los veredictos fueron 3 `Verified`, 1 `Contradicted` deliberado y 5 `Cannot be assessed`. Hubo 0 llamadas a un modelo, 0 tokens y USD 0 de API. El costo monetario de cómputo queda sin estimar. La corrida de referencia desde un clon limpio con Python 3.12.14 consumió 1,272 s de pared y 1,235 s de CPU. Los tiempos varían según la máquina. Con el destino público disponible, también se puede clonar mediante `git clone https://github.com/Reds222/PaperAudit.git`.

### Qué inspeccionar

- **Consistencia.** En [dispositivos](demo/01_devices/dossier.md), `paper.md` [línea 5](../examples/synthetic/01_devices/paper.md#L5) informa 6 de 10. [El cálculo](demo/01_devices/checks/check-8e78f867d5ddb900ba59ff2c.json) devuelve 60 % y el dossier registra `Verified` para ese porcentaje.
- **Discrepancia deliberada.** La [línea 9](../examples/synthetic/01_devices/paper.md#L9) informa 2 de 5 y 25 %. [El cálculo](demo/01_devices/checks/check-b9e763037721b2e2d43e4708.json) devuelve 40 %. El veredicto sintético es `Contradicted` para esa proporción.
- **Abstención.** En la carpeta [agrupada](../examples/synthetic/04_grouped/), la cohorte contiene identificadores repetidos y el promedio automático requiere observaciones independientes. El dossier generado cita el [CSV](../examples/synthetic/04_grouped/repeated.csv) y registra `Cannot be assessed`. Un perfil de datos queda identificado como perfil.

Los dossiers HTML se pueden abrir directamente desde `outputs/hackathon-demo/papers/`. El directorio versionado de dispositivos conserva el Markdown y los dos artefactos aritméticos generados. La demo vuelve a generar sus salidas completas. [Guion de grabación](DEMO_VIDEO.md)
