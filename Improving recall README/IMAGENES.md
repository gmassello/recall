# Imágenes que faltan para el README

El nuevo `README.md` referencia 4 archivos que todavía no existen en el repo.
Hasta que los subas, GitHub muestra el alt text roto en su lugar.

Creá la carpeta `docs/img/` en la raíz del repo y poné estos archivos:

| Archivo | Qué mostrar | Tamaño sugerido |
|---|---|---|
| `docs/img/demo.gif` | El flujo completo: generar ticket → diagnosticar (con el timeline de evidencia corriendo en vivo) → resolver → ver la memoria crecer | 880 px de ancho, 15–25 s, < 10 MB |
| `docs/img/queue.png` | Vista **ticket queue** con la cola cargada (después de *Load examples*), filtros visibles | 1200–1600 px de ancho |
| `docs/img/incident.png` | Vista **incident** con el timeline de evidencia y el diagnóstico final (root cause + mitigation + confidence) | 1200–1600 px de ancho |
| `docs/img/memory.png` | Vista **memory explorer** con los 25 incidentes sembrados | 1200–1600 px de ancho |

## Cómo capturarlas

1. Levantá el stack local (`uvicorn` + `npm run dev`) o abrí el demo desplegado.
2. Presioná **Load examples** para tener datos consistentes en las tres vistas.
3. Ventana del navegador en ~1440×900, zoom 100 %, sin devtools abierto.
4. Para el GIF alcanza con grabar la pantalla y convertir:

   ```bash
   # macOS: grabá con QuickTime → recall-demo.mov
   ffmpeg -i recall-demo.mov -vf "fps=12,scale=880:-1:flags=lanczos,split[a][b];[a]palettegen[p];[b][p]paletteuse" \
     -loop 0 docs/img/demo.gif
   ```

   Si pasa de 10 MB, bajá a `fps=10` o recortá el clip.
   Alternativa: subí un `.mp4` a la release y linkealo — GitHub reproduce video
   embebido en el README si lo subís arrastrándolo a un issue/PR y pegás la URL.

## Si preferís no poner imágenes por ahora

Borrá del `README.md`:

- El bloque `<p align="center">` que contiene `docs/img/demo.gif` (sección *What it does*).
- La sección `## Screens` completa, o reemplazá cada `<img ...>` de la tabla por
  el texto descriptivo de la fila de abajo.

## Reordenar el zip

- `README.md` → raíz del repo (reemplaza el actual).
- `github.md` → opcional, es solo mi registro de sincronización; podés borrarlo.
- Este archivo (`IMAGENES.md`) no va al repo.
