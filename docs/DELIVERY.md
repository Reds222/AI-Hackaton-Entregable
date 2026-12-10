# Entrega de PaperAudit en Kaggle

El material de trabajo fija el cierre en el **9 de diciembre de 2026 a las 23:59 de República Dominicana (UTC−4)**, el **10 de diciembre a las 03:59 UTC**. Falta confirmar la hora en la página oficial de la competencia.

## Enlaces de la entrega

| Enlace | Estado |
| --- | --- |
| Página oficial y formulario del reto en Kaggle | Pendiente. Usar la invitación oficial de la competencia. |
| Código accesible para evaluadores | Publicación pendiente. Destino previsto `https://github.com/Reds222/PaperAudit`. |
| Demostración reproducible y dossier de muestra | [Comandos](DEMO.md) · [Dossier sintético](demo/01_devices/dossier.md). Enlaces públicos disponibles después de publicar el repositorio. |
| Video accesible para evaluadores | Pendiente de grabar y subir. [Guion](DEMO_VIDEO.md) |
| Writeup publicado | Pendiente de pegar y publicar en Kaggle. [Texto final](KAGGLE_WRITEUP.md) |
| CI de la versión pública | Workflow incluido. Se ejecutará al publicar `main`. |

La especificación disponible pide el Writeup, el video y enlaces de publicación. El formulario oficial debe confirmar si la interfaz exige algún campo adicional, duración del video o formato específico. La lista incluye el dossier sintético como evidencia pública de la demo.

## Acciones manuales

1. Abre la invitación oficial en Kaggle y comprueba la hora de cierre, el equipo inscrito y los campos de entrega. Usa la cuenta participante.
2. Crea un repositorio público y vacío `Reds222/PaperAudit`. Con una sesión Git que tenga acceso al repositorio privado, clona exclusivamente la rama limpia y publica `main` con los comandos siguientes.
3. Graba la demo sintética con el guion, súbela según las reglas y comprueba que el enlace sea accesible para evaluadores.
4. Copia el [Writeup](KAGGLE_WRITEUP.md), reemplaza la línea del video por su enlace verificado y pega el texto en Kaggle. Si usas otro nombre de repositorio, actualiza también sus enlaces. Completa los campos del formulario con los enlaces públicos de la tabla.
5. Usa la vista previa para comprobar los enlaces de código, dossier y video. Pulsa el control de envío final y guarda la URL del Writeup y la confirmación de participación.

```bash
git clone --single-branch --no-tags --branch paperaudit-public-source \
  https://github.com/Reds222/AI-Hackaton.git PaperAudit
git -C PaperAudit branch -m main
git -C PaperAudit remote set-url origin https://github.com/Reds222/PaperAudit.git
git -C PaperAudit push -u origin main
```

Estado al preparar el paquete: la integración de GitHub rechazó con HTTP 403 la creación del repositorio público. Los archivos y el historial verificados se guardaron en la [rama privada de distribución](https://github.com/Reds222/AI-Hackaton/tree/paperaudit-public-source). Quedan por publicar el repositorio, el video y el Writeup, y por enviar la participación. El historial del corpus y los dossiers reales siguen en privado.
