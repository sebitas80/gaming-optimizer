# Gaming Optimizer

Optimizador de Windows para juegos: interfaz de cristal, back up antes de cada cambio, módulos de sistema y **347 perfiles temporales por juego** con su portada.

![Inicio](docs/img/inicio.png)

## Lo principal

- **Diagnóstico:** busca problemas reales (pantalla a menos Hz de los que admite, memoria sin XMP/EXPO, Modo de juego apagado, driver antiguo, disco lleno…). No cambia nada solo.
- **Medir FPS:** FPS medios y *1 % low* antes y después, para saber si un ajuste sirvió.
- **Honestidad:** cada ajuste dice si está *Documentado*, depende *Según el PC* o está *Sin pruebas*. "Recomendado" no incluye nada sin pruebas.
- **Instalar:** launchers, drivers y utilidades desde winget.

> **Aviso.** Cambia el registro, servicios y planes de energía de Windows como administrador. No hay mediciones de rendimiento que respalden los tweaks: varios solo ayudan en ciertos equipos. Úsalo bajo tu responsabilidad.

## Capturas

| Juegos | Perfil de un juego |
|---|---|
| ![Juegos](docs/img/juegos.png) | ![Perfil de un juego](docs/img/perfil.png) |
| **Diagnóstico** | **Medir FPS** |
| ![Diagnóstico](docs/img/diagnostico.png) | ![Medir FPS](docs/img/medir.png) |
| **Optimizar** | **Instalar** |
| ![Optimizar](docs/img/optimizar.png) | ![Instalar](docs/img/instalar.png) |
| **Back ups** | |
| ![Back ups](docs/img/backups.png) | |

Los datos de las capturas son de ejemplo. Las portadas pertenecen a sus editores.

## Requisitos y uso

Windows 10 u 11, Python 3.9 o superior y [pywebview](https://pywebview.flowrl.com) (usa Microsoft Edge WebView2, incluido en Windows 11).

```
pip install -r requirements.txt
python optimizer.py
```

Pide permisos de administrador al arrancar. Si falta `pywebview`, ofrece instalarlo.

## Qué incluye

- **99 módulos** en Rendimiento, NVIDIA, Gráficos, Procesador, Energía, Red, Sistema, Segundo plano, Comodidad, Privacidad, Limpieza y Mantenimiento, con buscador. Indican si tu PC ya los tiene activos o si no aplican a tu equipo.
- **Presets «Input lag» y «FPS»:** activan los ajustes de ese objetivo que aplican a tu PC, dejando fuera los que borran, quitan funciones o no tienen pruebas.
- **Recomendado:** solo 4, documentados, reversibles, sin quitar funciones ni gastar más energía: Modo de juego, juegos en ventana optimizados, sin grabación en segundo plano y gráfica potente para tus juegos. Cuánto mejoren depende de tu PC: compruébalo con *Medir FPS*.
- **347 juegos** en 12 categorías, con buscador; los que tienes instalados salen primero. Cada perfil es temporal: prioridad de CPU, plan de energía propio y ajustes específicos.
- **Configs guardadas:** guarda tu selección y repítela.

### Portadas y ejecutables

Las portadas se descargan de Steam y Microsoft Store la primera vez y quedan en `covers/`; no se envía ningún dato tuyo. Para usar una propia, copia `covers/<id>.jpg`.

Si un juego está instalado en Steam, el perfil detecta su ejecutable real. Para los demás usa los nombres del catálogo, y no todos están comprobados.

### NVIDIA y tarjeta de red

Los módulos de NVIDIA usan la API oficial del driver ([NVAPI](https://github.com/NVIDIA/nvapi)) y cambian el perfil global del Panel de control; se guardan en el back up como todo lo demás. Los de red solo tocan las opciones que tu adaptador ya ofrece.

### Ojo con estos

No entran en ningún preset automático que no sea el suyo y hay que activarlos a mano: **Sin integridad de memoria ni VBS** (reduce la seguridad; [Microsoft lo explica](https://support.microsoft.com/article/a255f612-2949-4373-a566-ff6f3f474613)), **Sin reposo del procesador** (mucho calor) y los que desactivan impresión, Bluetooth o servicios de Xbox.

### Medir FPS

Usa [PresentMon](https://github.com/GameTechDev/PresentMon) de Intel. Se descarga de su publicación oficial la primera vez, en `herramientas/`, y se comprueba su SHA-256 antes de cada uso. No se inyecta en el juego. Las mediciones quedan en `mediciones.json`.

### Inspiración

Ideas tomadas de [Pulse Optimizer](https://github.com/PulseOptimizer-app/PulseOptimizer), [Warden](https://github.com/wardenpc/warden), [GameShift](https://github.com/lhceist41/GameShift) y Pulse Center de [PulseHard](https://pulsehard.com/). El código es propio.

## Back up y restauración

- Cada valor se guarda en `back_ups/` **antes** de cambiarlo. Si no se puede guardar, no se cambia.
- `original.json` conserva el estado anterior a cualquier optimización. Lo usa **Restaurar original**.
- Cubre registro, servicios y plan de energía. **No** recupera archivos borrados (temporales, cachés, registros).
- Si borras la carpeta `back_ups/`, pierdes la posibilidad de restaurar.

### Perfiles de juego

Los ajustes que Windows solo lee al arrancar (HAGS, P-States, memoria, Nagle) necesitan un reinicio. Un perfil que los incluya dura ese arranque y se revierte solo en el **segundo** reinicio. También puedes pulsar **Revertir**.

Usa *Reiniciar*, no *Apagar*: con el inicio rápido de Windows, apagar no cuenta como reinicio.

La reversión automática es una tarea programada que ejecuta este programa como administrador. Guárdalo en una carpeta que otros usuarios no puedan modificar, y no lo muevas con un perfil activo.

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

## Para colaborar

- `optimizer.py`: módulos, back ups y restauración.
- `games.py` y `games_more.py`: catálogo de juegos. Agregar uno es una línea.
- `tweaks.py` y `tweaks_perf.py`: módulos adicionales, declarados como datos.
- `nvidia.py`: ajustes del driver de NVIDIA.
- `diagnostics.py`, `benchmark.py`, `apps.py`: diagnóstico, medición e instalador.
- `webui.py` y `ui/`: interfaz.

Las pruebas usan un Windows simulado, así que no cambian nada en tu equipo:

```
python -B -m unittest discover -s tests
```

Si cambias la interfaz, regenera las capturas (no ejecuta ningún módulo):

```
python -B tools/screenshots.py
```

## Licencia

MIT. Las portadas y los nombres de los juegos son de sus propietarios.
