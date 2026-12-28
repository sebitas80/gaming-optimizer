# Gaming Optimizer

Optimizador de Windows para juegos, con interfaz gráfica, back up antes de cada cambio, módulos de sistema (entre ellos, prioridad para GTA V / FiveM) y 28 perfiles temporales por juego. Un solo archivo de Python, sin dependencias.

> **Aviso.** Cambia el registro, servicios y planes de energía de Windows como administrador. No hay mediciones de rendimiento que respalden los tweaks: varios solo ayudan en ciertos equipos. Úsalo bajo tu responsabilidad.

![Menú principal](docs/img/menu.png)

## Capturas

| Modos de optimización | Selección de módulos |
|---|---|
| ![Modos de optimización](docs/img/optimizar.png) | ![Selección de módulos](docs/img/modulos.png) |
| **Perfil por juego** | **Back up y restauración** |
| ![Perfil por juego](docs/img/juegos.png) | ![Back up y restauración](docs/img/backup.png) |

Los back ups que se ven son de ejemplo.

## Requisitos y uso

Windows 10 u 11 y Python 3.9 o superior.

```
python optimizer.py
```

Pide permisos de administrador al arrancar.

## Qué incluye

- **22 módulos** que puedes marcar uno a uno. Los marcados con `!` borran archivos y no se pueden deshacer.
- **Recomendados:** 4 módulos, todos reversibles.
- **Perfiles por juego (temporales):** prioridad de CPU, plan de energía propio y ajustes específicos.
- **Configs guardadas:** guarda tu selección y repítela.

## Back up y restauración

- Cada valor se guarda en `back_ups/` **antes** de cambiarlo. Si no se puede guardar, no se cambia.
- `original.json` conserva el estado anterior a cualquier optimización. Lo usa **Restaurar Config Predeterminada**.
- Cubre registro, servicios y plan de energía. **No** recupera archivos borrados (temporales, cachés, registros).
- Si borras la carpeta `back_ups/`, pierdes la posibilidad de restaurar.

### Perfiles de juego

Los ajustes que Windows solo lee al arrancar (HAGS, P-States, memoria, Nagle) necesitan un reinicio. Un perfil que los incluya dura ese arranque y se revierte solo en el **segundo** reinicio. También puedes pulsar **Revertir ahora**.

Usa *Reiniciar*, no *Apagar*: con el inicio rápido de Windows, apagar no cuenta como reinicio.

La reversión automática es una tarea programada que ejecuta este script como administrador. Guárdalo en una carpeta que otros usuarios no puedan modificar, y no lo muevas con un perfil activo.

## Si usaste la versión 1.0

La v1.0 no guardaba los cambios de red ni de arranque. Para deshacerlos, en PowerShell como administrador y solo si ejecutaste esos módulos:

```
netsh int tcp set global autotuninglevel=normal
netsh int tcp set global timestamps=default
netsh int tcp set global ecncapability=default
netsh int tcp set global rsc=enabled
netsh int tcp set heuristics default
netsh int ip set global taskoffload=enabled
netsh interface teredo set state default
netsh interface 6to4 set state default
Enable-NetAdapterLso -Name *
Enable-NetAdapterPowerManagement -Name *
bcdedit /deletevalue disabledynamictick
bcdedit /deletevalue useplatformtick
```

Los back ups de registro de la v1.0 siguen funcionando: consérvalos en `back_ups/`.

## Pruebas

Usan un Windows simulado, así que no cambian nada en tu equipo.

```
python -B -m unittest discover -s tests
```

## Actualizar las capturas

Si cambias la interfaz, regenéralas (requiere Pillow; no ejecuta ningún módulo):

```
python -B tools/screenshots.py
```

## Licencia

MIT
