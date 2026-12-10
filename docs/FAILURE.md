# Fallo observado en el recorrido sintético inicial

En `outputs/first`, el artículo sintético de tres mediciones y 6 de 10 dispositivos debía emitir un recálculo del promedio y una comprobación aritmética. El comando de revisión produjo un dossier fallido. La salida anterior a la corrección permanece en el directorio local de esa ejecución.

Extracto del JSON anterior a la corrección, sin datos del concurso:

```json
{
  "state": "failed",
  "diagnostics": ["ValueError: check result is inconsistent with its executed artifact"],
  "findings": []
}
```

La validación interna comparaba el resultado ejecutado con el artefacto persistido. El escritor incluía dos campos de enlace nulos en la versión anterior al enlace, mientras el lector excluía siempre esos campos. La diferencia clasificaba todo el artículo como fallido aunque hubiera resultados. Se corrigió el contrato de escritura del artefacto y se volvió a ejecutar el recorrido. Las pruebas de extremo a extremo requieren resultados, trazas y veredictos, además de aceptar el esquema.

La primera prueba real de aislamiento reveló otra limitación del entorno. La máscara de permisos local dejaba el directorio de entrada del contenedor sin acceso de lectura para el usuario 65534. Docker devolvió `Permission denied` sobre `/input/run.py`; el caso de timeout tampoco llegaba a su carga útil. El ejecutor ahora garantiza el modo de sus directorios de preparación y mantiene el volumen de entrada de solo lectura. Tras el cambio, el script sintético comprobó la ausencia de red y de credenciales, y el caso de exceso de tiempo se detuvo en Docker.
