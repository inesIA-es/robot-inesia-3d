# Robot inesIA 3D (Blender + three.js)

Un robot animado construido solo con código: camina hacia la cámara, saluda y hace una pequeña reverencia en un plató circular, con un panel de imagen al lado. La misma escena existe en dos versiones: un script de Blender para renderizar vídeo y una página three.js para verla en el navegador.

> Probado en inesIA: puntuación técnica 8,7/10 · coste de la prueba: 0 € marginal (Claude Opus en Claude Code, por suscripción) · [entrada completa](https://inesia.cloud/blog/robot-inesia-3d-opus/) · [vídeo](https://youtu.be/J57kbJv1UiA)

## El problema

Quería una pieza 3D de marca para inesIA sin modelar a mano ni pagar un programa de animación: que el robot, el plató, la cámara y toda la animación salieran de código que pudiera leer, cambiar y reutilizar. Y quería comprobar hasta dónde llega un modelo de IA escribiendo ese código entero.

## Qué hace

- Construye la escena desde cero con primitivas: robot articulado (hombros, codos, cadera, rodillas, cabeza), plató circular con anillos, luces y panel con marco para tu imagen.
- Anima 192 fotogramas a 24 fps (8 segundos): caminata hacia la cámara, giro y saludo con el brazo derecho, reverencia final, y una órbita de cámara de 270º que empieza y termina de frente.
- Todo es determinista, sin azar: cada articulación y la cámara se calculan como función del fotograma, así que el render sale igual siempre.
- Versión Blender (probada con 4.3.2, sin complementos) con modos de vista previa, secuencia completa y guardar el `.blend`; elige EEVEE si funciona en tu máquina y si no pasa a Cycles por CPU.
- Versión three.js en un solo HTML, con las mismas funciones de pose y cámara, controles de pausa y reinicio, y parámetro `?t=` para fijar un instante.
- Límites honestos: el robot es de primitivas, sin rig de huesos; ideal para reutilizar y modificar por código, no para animar a mano. Sin GPU el render va por software y tarda.

**La imagen del panel no viene en este repositorio.** Pon tu imagen con este nombre: `pon-tu-imagen.jpg`, en la misma carpeta que el script y el HTML. Se ve entera, sin recorte; una imagen cuadrada es lo que mejor encaja.

## Uso

Blender:

```bash
# Pon primero tu imagen como pon-tu-imagen.jpg junto al script.
# Vista previa: fotogramas 1, 60, 120 y 192 a 640x360 → render/preview-XXXX.png
blender -b --factory-startup --python robot_inesia_blender.py -- --modo preview
# Secuencia completa 1280x720 → render/frames/frame_XXXX.png
blender -b --factory-startup --python robot_inesia_blender.py -- --modo secuencia
# Guardar la escena → robot-inesia.blend
blender -b --factory-startup --python robot_inesia_blender.py -- --modo blend
```

Opciones extra (después de `--`): `--resolucion ANCHOxALTO`, `--frames INICIO-FIN` (solo secuencia), `--motor auto|eevee|cycles` y `--muestras N` (32 por defecto). Vídeo a partir de la secuencia:

```bash
ffmpeg -framerate 24 -i render/frames/frame_%04d.png -c:v libx264 -pix_fmt yuv420p -crf 18 render/robot-inesia.mp4
```

three.js (necesita internet para cargar three.js 0.170.0 desde jsDelivr, o cambia las rutas del `importmap` por tu copia):

```bash
python3 -m http.server 8080
# http://localhost:8080/robot-inesia-threejs.html
# http://localhost:8080/robot-inesia-threejs.html?t=3.5  → instante fijo, sin animar
```

## La prueba

El 2026-12-23 le pedí a Claude Opus, en Claude Code por suscripción, que escribiera la escena completa en Blender y su gemela en three.js, y la grabé trabajando. Salió el robot caminando, saludando de frente y haciendo la reverencia, con la cámara orbitando 270º sin tapar nunca al robot ni al panel. Puntuación técnica: **8,7/10**. Coste marginal: **0 €** (suscripción ya pagada; la cuota semanal pasó del 4 % al 6 %). Lo que no salió perfecto: el robot es de primitivas y se nota de cerca, y el render sin GPU es lento.

- Entrada completa: https://inesia.cloud/blog/robot-inesia-3d-opus/
- Vídeo: https://youtu.be/J57kbJv1UiA
- Ficha en Recursos: https://inesia.cloud/recursos/?r=robot-inesia-en-3d-blender-three-js

## Origen

Código propio de inesIA, escrito para esta prueba con Claude Opus en Claude Code por suscripción. La versión three.js carga la librería three.js (licencia MIT) desde el CDN jsDelivr; no se incluye código de terceros en este repositorio.

## Licencia

MIT. La marca inesIA y los contenidos de inesia.cloud no están incluidos.
