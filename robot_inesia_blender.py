# -*- coding: utf-8 -*-
"""
Robot inesIA — estudio 3D construido desde cero con Blender 4.3 (Python).

Uso (headless):
  blender -b --factory-startup --python robot_inesia_blender.py -- --modo preview
  blender -b --factory-startup --python robot_inesia_blender.py -- --modo secuencia
  blender -b --factory-startup --python robot_inesia_blender.py -- --modo blend

Opciones:
  --modo preview|secuencia|blend   (obligatoria)
  --resolucion ANCHOxALTO          p. ej. 1920x1080 (por defecto: 640x360 preview, 1280x720 secuencia)
  --frames INICIO-FIN              p. ej. 85-168 (solo secuencia; por defecto 1-192)
  --motor auto|eevee|cycles        auto = EEVEE si funciona en esta máquina; si no, Cycles CPU
  --muestras N                     muestras de render (por defecto 32)

Antes de renderizar, pon tu imagen (cuadrada) como pon-tu-imagen.jpg junto a este
script: es la que se ve entera en el panel. El repositorio no incluye ninguna imagen.

El script es determinista: no usa azar ni dependencias externas. Toda la animación
se calcula con funciones del número de fotograma y se guarda como fotogramas clave.
"""

import math
import os
import subprocess
import sys
import time

import bpy
from mathutils import Euler, Matrix, Vector

# ---------------------------------------------------------------------------
# CONSTANTES (cámbialas aquí para reutilizar la escena)
# ---------------------------------------------------------------------------
FPS = 24
DURACION_S = 8
FRAMES_TOTALES = FPS * DURACION_S          # 192

# Tramos de la animación (fotogramas, ambos incluidos)
CAMINAR = (1, 84)        # camina hacia cámara
SALUDAR = (85, 168)      # se detiene, se da la vuelta hacia la cámara y saluda con el brazo derecho
GIRO_HACIA_CAMARA = (86, 104)   # el robot se gira para quedar de frente a la cámara
BRAZO_ARRIBA = (100, 166)       # brazo derecho levantado y oscilando (ya de frente/tres cuartos)
REVERENCIA = (169, 192)  # pequeña reverencia y asentimiento

# Colores de marca (hex sRGB)
CREMA = "#FFF6EA"
TINTA = "#191932"
MANDARINA = "#E85D1F"
LAVANDA = "#C5C3F5"
MARINO = "#12284B"
CREMA_PLATO = "#F2E4D0"   # crema algo más oscura para separar el plató del fondo

RESOLUCION_SECUENCIA = (1280, 720)
RESOLUCION_PREVIEW = (640, 360)
FRAMES_PREVIEW = (1, 60, 120, 192)

# Escena
RADIO_PLATO = 3.3
ALTO_PLATO = 0.12
INICIO_ROBOT_Y = 2.3          # el robot empieza al fondo (+Y) y camina hacia -Y (cámara)
FIN_ROBOT_Y = 0.0
GIRO_ROBOT_SALUDO = -155.0    # grados: orientación durante el saludo (mira a la cámara, ±25º)
GIRO_ROBOT_FINAL = -90.0      # grados: orientación final, de frente a la cámara final
CICLO_PASO = 24               # fotogramas por ciclo de marcha (2 pasos)

# Cámara: órbita de 270º (dentro del rango 240-300º pedido), por tramos:
# casi todo el giro durante la caminata, deriva lenta durante el saludo y el resto en el cierre.
# (fotograma inicial, fotograma final, grados al inicio, grados al final); frena en cada empalme.
ORBITA_TRAMOS = ((1, 90, 0.0, 180.0), (90, 168, 180.0, 230.0), (168, 190, 230.0, 270.0))
ORBITA_GRADOS = ORBITA_TRAMOS[-1][3]
AZIMUT_INICIAL = -90.0        # cámara en -Y: encuadre frontal del robot
DISTANCIA_CERCA, DISTANCIA_LEJOS = 7.0, 7.0
ALTURA_BAJA, ALTURA_ALTA = 1.75, 5.2   # grúa: la altura máxima mira por encima del panel al cruzar su diagonal
FOCAL_MM = 40

# Panel de imagen (plano cuadrado con marco). Imagen ENTERA, sin recorte.
# La imagen no viene en el repositorio: pon tu imagen como pon-tu-imagen.jpg junto al script.
IMAGEN_PANEL = "pon-tu-imagen.jpg"  # pon tu imagen con este nombre, junto a este script
LADO_IMAGEN = 1.5
POS_PANEL = Vector((2.05, 2.05, ALTO_PLATO))   # en una esquina del plató, visible al inicio y al final
GIRO_PANEL = -45.0                              # mira a medio camino entre la cámara inicial y la final
ALTO_PIE_PANEL = 0.12                           # pie bajo: el panel tapa menos cuando la cámara pasa por detrás

# Rutas: todo cuelga de la carpeta de este script (imagen, render/, .blend)
DIR_PROYECTO = os.path.dirname(os.path.abspath(__file__))
DIR_RENDER = os.path.join(DIR_PROYECTO, "render")


# ---------------------------------------------------------------------------
# Utilidades
# ---------------------------------------------------------------------------
def hex_a_lineal(h, alfa=1.0):
    """Convierte #RRGGBB (sRGB) a RGBA lineal, que es lo que esperan los nodos."""
    h = h.lstrip("#")
    canales = []
    for i in (0, 2, 4):
        c = int(h[i:i + 2], 16) / 255.0
        canales.append(c / 12.92 if c <= 0.04045 else ((c + 0.055) / 1.055) ** 2.4)
    return (*canales, alfa)


def suave(x):
    """Smoothstep 0..1 con recorte."""
    x = max(0.0, min(1.0, x))
    return x * x * (3 - 2 * x)


def muy_suave(x):
    """Smootherstep 0..1 (arranque y parada más dulces)."""
    x = max(0.0, min(1.0, x))
    return x * x * x * (x * (6 * x - 15) + 10)


def tramo(f, a, b):
    """Progreso 0..1 del fotograma f dentro del tramo [a, b]."""
    return max(0.0, min(1.0, (f - a) / float(b - a)))


def leer_argumentos():
    argv = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else []
    opciones = {"modo": None, "resolucion": None, "frames": None, "motor": "auto", "muestras": None}
    i = 0
    while i < len(argv):
        clave = argv[i].lstrip("-")
        if clave in opciones and i + 1 < len(argv):
            opciones[clave] = argv[i + 1]
            i += 2
        else:
            raise SystemExit("Argumento no reconocido: %s" % argv[i])
    if opciones["modo"] not in ("preview", "secuencia", "blend"):
        raise SystemExit("Indica --modo preview|secuencia|blend")
    if opciones["resolucion"]:
        ancho, alto = opciones["resolucion"].lower().split("x")
        opciones["resolucion"] = (int(ancho), int(alto))
    if opciones["frames"]:
        ini, fin = opciones["frames"].split("-")
        opciones["frames"] = (int(ini), int(fin))
    if opciones["motor"] not in ("auto", "eevee", "cycles"):
        raise SystemExit("--motor debe ser auto, eevee o cycles")
    if opciones["muestras"]:
        opciones["muestras"] = int(opciones["muestras"])
    return opciones


# ---------------------------------------------------------------------------
# Materiales
# ---------------------------------------------------------------------------
_materiales = {}


def material(nombre, color, rugosidad=0.45, metal=0.0, emision=0.0, color_emision=None, capa=0.0):
    if nombre in _materiales:
        return _materiales[nombre]
    m = bpy.data.materials.new(nombre)
    m.use_nodes = True
    p = m.node_tree.nodes["Principled BSDF"]
    p.inputs["Base Color"].default_value = hex_a_lineal(color)
    p.inputs["Roughness"].default_value = rugosidad
    p.inputs["Metallic"].default_value = metal
    p.inputs["Coat Weight"].default_value = capa
    if emision > 0:
        p.inputs["Emission Color"].default_value = hex_a_lineal(color_emision or color)
        p.inputs["Emission Strength"].default_value = emision
    _materiales[nombre] = m
    return m


def material_imagen_panel():
    """Imagen del panel como emisión pura: se ve con sus colores reales, sin retoque."""
    m = bpy.data.materials.new("ImagenPanel")
    m.use_nodes = True
    nodos, enlaces = m.node_tree.nodes, m.node_tree.links
    nodos.clear()
    salida = nodos.new("ShaderNodeOutputMaterial")
    emision = nodos.new("ShaderNodeEmission")
    tex = nodos.new("ShaderNodeTexImage")
    ruta = os.path.join(DIR_PROYECTO, IMAGEN_PANEL)
    img = bpy.data.images.load(ruta, check_existing=True)
    img.colorspace_settings.name = "sRGB"
    tex.image = img
    tex.extension = "CLIP"          # coordenadas 0..1 exactas: la imagen entera, sin repetir ni recortar
    tex.interpolation = "Linear"
    emision.inputs["Strength"].default_value = 1.0
    enlaces.new(tex.outputs["Color"], emision.inputs["Color"])
    enlaces.new(emision.outputs["Emission"], salida.inputs["Surface"])
    return m


# ---------------------------------------------------------------------------
# Geometría
# ---------------------------------------------------------------------------
def vacio(nombre, padre=None, pos=(0, 0, 0)):
    e = bpy.data.objects.new(nombre, None)
    e.empty_display_size = 0.1
    bpy.context.scene.collection.objects.link(e)
    e.parent = padre
    e.location = pos
    return e


def _finalizar(obj, nombre, mat, padre, pos, suavizar=True):
    obj.name = nombre
    obj.data.name = nombre
    if mat:
        obj.data.materials.append(mat)
    if suavizar and obj.type == "MESH":
        obj.data.shade_smooth()
    obj.parent = padre
    obj.location = pos
    return obj


def caja_redondeada(nombre, tam, radio, mat, padre=None, pos=(0, 0, 0)):
    """Caja de dimensiones reales `tam` con bordes biselados redondeados."""
    bpy.ops.mesh.primitive_cube_add(size=1)
    obj = bpy.context.active_object
    obj.data.transform(Matrix.Diagonal((*tam, 1.0)))
    bisel = obj.modifiers.new("Bisel", "BEVEL")
    bisel.width = radio
    bisel.segments = 6
    bisel.limit_method = "NONE"
    bisel.harden_normals = True
    return _finalizar(obj, nombre, mat, padre, pos)


def esfera(nombre, radio, mat, padre=None, pos=(0, 0, 0), escala=(1, 1, 1)):
    bpy.ops.mesh.primitive_uv_sphere_add(radius=radio, segments=32, ring_count=16)
    obj = bpy.context.active_object
    obj.data.transform(Matrix.Diagonal((*escala, 1.0)))
    return _finalizar(obj, nombre, mat, padre, pos)


def cilindro(nombre, radio, largo, mat, padre=None, pos=(0, 0, 0), colgando=False, rot=None):
    """Cilindro vertical; con colgando=True su extremo superior queda en el origen (para extremidades)."""
    bpy.ops.mesh.primitive_cylinder_add(radius=radio, depth=largo, vertices=32)
    obj = bpy.context.active_object
    if colgando:
        obj.data.transform(Matrix.Translation((0, 0, -largo / 2)))
    if rot:
        obj.data.transform(Euler([math.radians(a) for a in rot]).to_matrix().to_4x4())
    bisel = obj.modifiers.new("Bisel", "BEVEL")
    bisel.width = min(radio * 0.35, 0.02)
    bisel.segments = 3
    bisel.harden_normals = True
    return _finalizar(obj, nombre, mat, padre, pos)


def anillo(nombre, radio_mayor, radio_menor, mat, pos=(0, 0, 0)):
    bpy.ops.mesh.primitive_torus_add(major_radius=radio_mayor, minor_radius=radio_menor,
                                     major_segments=128, minor_segments=16)
    obj = bpy.context.active_object
    return _finalizar(obj, nombre, mat, None, pos)


def arco(nombre, radio, ang_ini, ang_fin, grosor, mat, padre, pos):
    """Curva en arco (plano XZ) con grosor: la sonrisa."""
    curva = bpy.data.curves.new(nombre, "CURVE")
    curva.dimensions = "3D"
    curva.bevel_depth = grosor
    curva.bevel_resolution = 4
    curva.use_fill_caps = True
    spl = curva.splines.new("POLY")
    n = 24
    spl.points.add(n - 1)
    for i in range(n):
        a = math.radians(ang_ini + (ang_fin - ang_ini) * i / (n - 1))
        spl.points[i].co = (radio * math.cos(a), 0.0, radio * math.sin(a), 1.0)
    obj = bpy.data.objects.new(nombre, curva)
    bpy.context.scene.collection.objects.link(obj)
    obj.data.materials.append(mat)
    obj.parent = padre
    obj.location = pos
    return obj


def texto(nombre, cuerpo, tam, mat, padre, pos, rot=(90, 0, 0)):
    cur = bpy.data.curves.new(nombre, "FONT")
    cur.body = cuerpo
    cur.size = tam
    cur.extrude = 0.012
    cur.bevel_depth = 0.003
    cur.align_x = "CENTER"
    cur.align_y = "CENTER"
    obj = bpy.data.objects.new(nombre, cur)
    bpy.context.scene.collection.objects.link(obj)
    obj.data.materials.append(mat)
    obj.parent = padre
    obj.location = pos
    obj.rotation_euler = [math.radians(a) for a in rot]
    return obj


# ---------------------------------------------------------------------------
# Construcción de la escena
# ---------------------------------------------------------------------------
def limpiar_escena():
    bpy.ops.object.select_all(action="SELECT")
    bpy.ops.object.delete()
    for coleccion in (bpy.data.meshes, bpy.data.materials, bpy.data.lights, bpy.data.cameras, bpy.data.curves):
        for bloque in list(coleccion):
            coleccion.remove(bloque)


def crear_mundo():
    """Fondo crema exacto para la cámara y luz ambiental crema más tenue para el resto."""
    mundo = bpy.data.worlds.new("FondoCrema")
    bpy.context.scene.world = mundo
    mundo.use_nodes = True
    nodos, enlaces = mundo.node_tree.nodes, mundo.node_tree.links
    nodos.clear()
    salida = nodos.new("ShaderNodeOutputWorld")
    camino = nodos.new("ShaderNodeLightPath")
    mezcla = nodos.new("ShaderNodeMixShader")
    fondo_cam = nodos.new("ShaderNodeBackground")
    fondo_luz = nodos.new("ShaderNodeBackground")
    fondo_cam.inputs["Color"].default_value = hex_a_lineal(CREMA)
    fondo_cam.inputs["Strength"].default_value = 1.0
    fondo_luz.inputs["Color"].default_value = hex_a_lineal(CREMA)
    fondo_luz.inputs["Strength"].default_value = 0.45
    enlaces.new(camino.outputs["Is Camera Ray"], mezcla.inputs["Fac"])
    enlaces.new(fondo_luz.outputs["Background"], mezcla.inputs[1])
    enlaces.new(fondo_cam.outputs["Background"], mezcla.inputs[2])
    enlaces.new(mezcla.outputs["Shader"], salida.inputs["Surface"])


def material_suelo():
    """Suelo crema iluminado cerca del plató (recibe sombras) que, con la distancia, pasa a
    emisión crema exacta: así se funde con el fondo sin franja oscura ni borde visible."""
    m = bpy.data.materials.new("SueloCrema")
    m.use_nodes = True
    nodos, enlaces = m.node_tree.nodes, m.node_tree.links
    principled = nodos["Principled BSDF"]
    principled.inputs["Base Color"].default_value = hex_a_lineal(CREMA)
    principled.inputs["Roughness"].default_value = 0.9
    salida = nodos["Material Output"]
    coords = nodos.new("ShaderNodeTexCoord")
    longitud = nodos.new("ShaderNodeVectorMath")
    longitud.operation = "LENGTH"
    rango = nodos.new("ShaderNodeMapRange")
    rango.inputs["From Min"].default_value = RADIO_PLATO + 1.5
    rango.inputs["From Max"].default_value = RADIO_PLATO + 9.0
    rango.interpolation_type = "SMOOTHSTEP"
    emision = nodos.new("ShaderNodeEmission")
    emision.inputs["Color"].default_value = hex_a_lineal(CREMA)
    emision.inputs["Strength"].default_value = 1.0
    mezcla = nodos.new("ShaderNodeMixShader")
    enlaces.new(coords.outputs["Object"], longitud.inputs[0])
    enlaces.new(longitud.outputs["Value"], rango.inputs["Value"])
    enlaces.new(rango.outputs["Result"], mezcla.inputs["Fac"])
    enlaces.new(principled.outputs["BSDF"], mezcla.inputs[1])
    enlaces.new(emision.outputs["Emission"], mezcla.inputs[2])
    enlaces.new(mezcla.outputs["Shader"], salida.inputs["Surface"])
    return m


def crear_plato():
    m_suelo = material_suelo()
    m_plato = material("PlatoCrema", CREMA_PLATO, rugosidad=0.6)
    m_lav = material("Lavanda", LAVANDA, rugosidad=0.35)
    m_man = material("MandarinaBrillo", MANDARINA, rugosidad=0.3, emision=0.6)
    m_marino = material("Marino", MARINO, rugosidad=0.4)

    # Suelo infinito crema (recibe sombras y se funde con el fondo)
    bpy.ops.mesh.primitive_circle_add(radius=150, vertices=128, fill_type="NGON")
    _finalizar(bpy.context.active_object, "Suelo", m_suelo, None, (0, 0, 0), suavizar=False)

    # Tarima circular
    cilindro("Plato", RADIO_PLATO, ALTO_PLATO, m_plato, pos=(0, 0, ALTO_PLATO / 2))
    cilindro("ZocaloMarino", RADIO_PLATO + 0.02, 0.035, m_marino, pos=(0, 0, 0.02))
    # Anillos lavanda/mandarina
    anillo("AnilloBordeLavanda", RADIO_PLATO, 0.05, m_lav, pos=(0, 0, ALTO_PLATO))
    anillo("AnilloMandarina", RADIO_PLATO - 0.45, 0.025, m_man, pos=(0, 0, ALTO_PLATO))
    anillo("AnilloInteriorLavanda", 1.25, 0.022, m_lav, pos=(0, 0, ALTO_PLATO))
    anillo("AnilloExteriorLavanda", RADIO_PLATO + 0.6, 0.03, m_lav, pos=(0, 0, 0.0))


def crear_panel_imagen():
    """Panel cuadrado con marco tinta y filete mandarina; el plano usa la imagen completa (UV 0..1)."""
    m_tinta = material("Tinta", TINTA, rugosidad=0.4)
    m_man = material("Mandarina", MANDARINA, rugosidad=0.35)
    base = vacio("PanelImagen", None, POS_PANEL)
    base.rotation_euler = (0, 0, math.radians(GIRO_PANEL))
    alto_centro = ALTO_PIE_PANEL + LADO_IMAGEN / 2 + 0.12

    cilindro("PiePanel", 0.35, 0.05, m_tinta, base, (0, 0.02, 0.025))
    # El mástil termina dentro del marco: no asoma por la trasera ni tapa el logo
    cilindro("MastilPanel", 0.03, alto_centro, m_tinta, base, (0, 0.02, alto_centro / 2))
    marco_lado = LADO_IMAGEN + 0.16
    caja_redondeada("MarcoTinta", (marco_lado, 0.07, marco_lado), 0.03, m_tinta, base, (0, 0.02, alto_centro))
    caja_redondeada("FileteMandarina", (LADO_IMAGEN + 0.05, 0.02, LADO_IMAGEN + 0.05), 0.01, m_man, base,
                    (0, -0.02, alto_centro))

    # Plano: la UV por defecto cubre 0..1 en ambos ejes → imagen entera, sin recortar.
    bpy.ops.mesh.primitive_plane_add(size=LADO_IMAGEN)
    plano = bpy.context.active_object
    # Girado para quedar vertical mirando a -Y local; +Y local de la UV pasa a +Z (imagen derecha, sin espejo).
    plano.data.transform(Euler((math.radians(90), 0, 0)).to_matrix().to_4x4())
    _finalizar(plano, "ImagenPanel", material_imagen_panel(), base, (0, -0.035, alto_centro), suavizar=False)

    # Trasera de marca (se ve cuando la cámara pasa por detrás del panel): placa crema con el
    # logo «inesIA» en tinta y el punto mandarina. Algo de emisión para que no quede gris en sombra.
    m_trasera = material("TraseraCrema", CREMA, rugosidad=0.5, emision=0.35)
    m_logo = material("LogoTinta", TINTA, rugosidad=0.4, emision=0.15)
    m_punto = material("PuntoMandarina", MANDARINA, rugosidad=0.3, emision=0.8)
    caja_redondeada("TraseraPanel", (marco_lado - 0.06, 0.012, marco_lado - 0.06), 0.005, m_trasera, base,
                    (0, 0.059, alto_centro))
    # rotación Z 180º: el texto mira a +Y local y se lee bien desde detrás (sin espejo)
    texto("LogoTrasera", "inesIA", LADO_IMAGEN * 0.28, m_logo, base, (0, 0.066, alto_centro + 0.08),
          rot=(90, 0, 180))
    cilindro("PuntoTrasera", LADO_IMAGEN * 0.045, 0.02, m_punto, base,
             (0, 0.07, alto_centro - LADO_IMAGEN * 0.2), rot=(90, 0, 0))
    return base, alto_centro


def crear_robot():
    """Robot articulado mediante vacíos (articulaciones). Devuelve un diccionario de articulaciones."""
    m_crema = material("CuerpoCrema", CREMA, rugosidad=0.35, capa=0.3)
    m_tinta = material("Tinta", TINTA, rugosidad=0.4)
    m_lav = material("Lavanda", LAVANDA, rugosidad=0.35)
    m_man = material("Mandarina", MANDARINA, rugosidad=0.35)
    m_marino = material("Marino", MARINO, rugosidad=0.4)
    m_pantalla = material("Pantalla", TINTA, rugosidad=0.15, capa=1.0)
    m_ojos = material("OjosLuz", LAVANDA, rugosidad=0.3, emision=6.0, color_emision="#E9E8FF")
    m_antena = material("AntenaLuz", MANDARINA, rugosidad=0.3, emision=3.0)

    a = {}
    raiz = vacio("Robot", None, (0, INICIO_ROBOT_Y, ALTO_PLATO))
    pelvis = vacio("Pelvis", raiz, (0, 0, 0.62))
    torso = vacio("Torso", pelvis, (0, 0, 0))
    a.update(raiz=raiz, pelvis=pelvis, torso=torso)

    # Cadera y tronco
    caja_redondeada("Cadera", (0.5, 0.38, 0.16), 0.06, m_tinta, torso, (0, 0, 0.04))
    caja_redondeada("Tronco", (0.72, 0.5, 0.62), 0.16, m_crema, torso, (0, 0, 0.43))
    caja_redondeada("Cinturon", (0.735, 0.515, 0.06), 0.03, m_marino, torso, (0, 0, 0.17))
    texto("TextoPecho", "inesIA", 0.17, m_tinta, torso, (0, -0.255, 0.5))
    cilindro("BotonCorazon", 0.045, 0.03, m_antena, torso, (0, -0.25, 0.31), rot=(90, 0, 0))

    # Cuello y cabeza
    cilindro("Cuello", 0.08, 0.1, m_tinta, torso, (0, 0, 0.77))
    cabeza = vacio("Cabeza", torso, (0, 0, 0.78))
    a["cabeza"] = cabeza
    caja_redondeada("Craneo", (0.68, 0.52, 0.5), 0.17, m_crema, cabeza, (0, 0, 0.28))
    caja_redondeada("Pantalla", (0.54, 0.06, 0.36), 0.08, m_pantalla, cabeza, (0, -0.235, 0.28))
    for lado, x in (("I", 0.12), ("D", -0.12)):
        esfera("Ojo" + lado, 0.05, m_ojos, cabeza, (x, -0.268, 0.32), escala=(1.0, 0.35, 1.35))
        cilindro("Oreja" + lado, 0.085, 0.07, m_lav, cabeza, (x * 2.9, 0, 0.28), rot=(0, 90, 0))
    arco("Sonrisa", 0.1, 200, 340, 0.014, m_ojos, cabeza, (0, -0.27, 0.25))
    cilindro("Antena", 0.016, 0.2, m_tinta, cabeza, (0, 0, 0.62))
    esfera("BolaAntena", 0.065, m_antena, cabeza, (0, 0, 0.75))

    # Brazos (hombro → codo → mano). Derecho del robot = -X (el robot mira a -Y).
    for lado, x in (("I", 0.43), ("D", -0.43)):
        hombro = vacio("Hombro" + lado, torso, (x, 0, 0.6))
        esfera("BolaHombro" + lado, 0.095, m_lav, hombro)
        cilindro("Brazo" + lado, 0.055, 0.25, m_tinta, hombro, colgando=True)
        codo = vacio("Codo" + lado, hombro, (0, 0, -0.25))
        esfera("BolaCodo" + lado, 0.065, m_lav, codo)
        cilindro("Antebrazo" + lado, 0.05, 0.22, m_tinta, codo, colgando=True)
        esfera("Mano" + lado, 0.09, m_man, codo, (0, 0, -0.27), escala=(0.85, 1.0, 1.1))
        a["hombro" + lado], a["codo" + lado] = hombro, codo

    # Piernas (cadera → rodilla → pie)
    for lado, x in (("I", 0.16), ("D", -0.16)):
        cadera = vacio("Muslo" + lado, pelvis, (x, 0, 0))
        cilindro("Pierna" + lado, 0.07, 0.27, m_tinta, cadera, colgando=True)
        rodilla = vacio("Rodilla" + lado, cadera, (0, 0, -0.27))
        esfera("BolaRodilla" + lado, 0.075, m_lav, rodilla)
        cilindro("Espinilla" + lado, 0.065, 0.24, m_tinta, rodilla, colgando=True)
        caja_redondeada("Pie" + lado, (0.18, 0.28, 0.1), 0.045, m_marino, rodilla, (0, -0.04, -0.3))
        a["cadera" + lado], a["rodilla" + lado] = cadera, rodilla
    return a


def crear_luces():
    def area(nombre, energia, tam, pos, color="#FFFFFF"):
        datos = bpy.data.lights.new(nombre, "AREA")
        datos.energy = energia
        datos.size = tam
        datos.color = hex_a_lineal(color)[:3]
        obj = bpy.data.objects.new(nombre, datos)
        bpy.context.scene.collection.objects.link(obj)
        obj.location = pos
        direccion = Vector((0, 0, 1.0)) - Vector(pos)
        obj.rotation_euler = direccion.to_track_quat("-Z", "Y").to_euler()
        return obj

    area("LuzPrincipal", 900, 4.0, (-4.5, -5.0, 6.5), "#FFF3E6")   # clave suave desde delante-izquierda
    area("LuzRelleno", 300, 5.0, (5.5, -3.0, 3.5), "#EEF0FF")      # relleno frío lavanda
    area("LuzContra", 500, 3.0, (1.0, 6.0, 5.5), "#FFE2D0")        # contraluz para despegar del fondo
    area("LuzContra2", 350, 3.0, (-6.0, 2.0, 5.0), "#FFFFFF")      # contraluz para el final girado


# ---------------------------------------------------------------------------
# Animación (todo función del fotograma → determinista)
# ---------------------------------------------------------------------------
def pose(f):
    """Devuelve un diccionario {articulación: (loc, rot_grados)} para el fotograma f."""
    p = {}
    # --- Desplazamiento del robot hacia cámara (frenando suavemente al final del tramo) ---
    avance = muy_suave(tramo(f, CAMINAR[0], CAMINAR[1] + 4))
    y = INICIO_ROBOT_Y + (FIN_ROBOT_Y - INICIO_ROBOT_Y) * avance
    # Amplitud de la marcha: entra en los 6 primeros fotogramas y se apaga al detenerse
    amp = suave(tramo(f, 1, 7)) * (1 - suave(tramo(f, CAMINAR[1] - 14, CAMINAR[1] + 2)))
    fase = 2 * math.pi * (f - 1) / CICLO_PASO
    s = math.sin(fase)

    # Giro del robot: se vuelve hacia la cámara para saludar y se ajusta a la cámara final en el cierre
    giro = GIRO_ROBOT_SALUDO * muy_suave(tramo(f, *GIRO_HACIA_CAMARA))
    giro += (GIRO_ROBOT_FINAL - GIRO_ROBOT_SALUDO) * muy_suave(tramo(f, ORBITA_TRAMOS[2][0], ORBITA_TRAMOS[2][1]))
    p["raiz"] = ((0, y, ALTO_PLATO), (0, 0, giro))

    # Rebote corporal (dos por ciclo) y leve balanceo lateral
    rebote = 0.035 * amp * (0.5 - 0.5 * math.cos(2 * fase))
    p["pelvis"] = ((0, 0, 0.62 + rebote - 0.02 * amp), (0, 0, 4 * amp * s))

    # Piernas: ángulo negativo en X = pierna hacia delante (-Y)
    for lado, signo in (("I", 1), ("D", -1)):
        muslo = -26 * amp * s * signo
        # la rodilla se dobla sobre todo cuando la pierna pasa hacia delante
        rodilla = 34 * amp * max(0.0, signo * math.cos(fase)) + 6 * amp
        p["cadera" + lado] = ((signo * 0.16, 0, 0), (muslo, 0, 0))
        p["rodilla" + lado] = ((0, 0, -0.27), (rodilla, 0, 0))

    # Brazos: balanceo opuesto a las piernas
    for lado, signo in (("I", 1), ("D", -1)):
        x = 0.43 if lado == "I" else -0.43
        # rotación Y negativa separa el brazo izquierdo (+X) del cuerpo; positiva el derecho (-X)
        p["hombro" + lado] = ((x, 0, 0.6), (30 * amp * s * signo, -signo * 6, 0))
        p["codo" + lado] = ((0, 0, -0.25), (-18 * amp, 0, 0))

    # --- Saludo con el brazo derecho (-X) ---
    sube = (suave(tramo(f, BRAZO_ARRIBA[0], BRAZO_ARRIBA[0] + 12))
            * (1 - suave(tramo(f, BRAZO_ARRIBA[1] - 12, BRAZO_ARRIBA[1] + 2))))
    if sube > 0:
        osc = math.sin(2 * math.pi * (f - BRAZO_ARRIBA[0]) / 14.0)
        # rotación en Y positiva levanta el brazo hacia fuera (-X) y arriba
        p["hombroD"] = ((-0.43, 0, 0.6), (-10 * sube, 6 + (144 + 8 * osc) * sube, 0))
        p["codoD"] = ((0, 0, -0.25), (0, (20 + 28 * osc) * sube, 0))
    # Cabeza: ladeo simpático durante el saludo + asentimiento en el cierre
    ladeo = 8 * sube
    asiente = 0.0
    reverencia = 0.0
    if f >= REVERENCIA[0]:
        t = tramo(f, REVERENCIA[0], REVERENCIA[1])
        reverencia = 18 * math.sin(math.pi * min(1.0, t / 0.7))           # baja y sube
        asiente = 12 * math.sin(math.pi * max(0.0, (t - 0.55) / 0.45))    # pequeño sí con la cabeza
    p["cabeza"] = ((0, 0, 0.78), (asiente + 3 * amp * math.sin(2 * fase), ladeo, 0))
    p["torso"] = ((0, 0, 0), (reverencia, 0, 0))
    return p


def azimut_camara(f):
    """Grados recorridos por la órbita en el fotograma f (0 = frontal)."""
    grados = ORBITA_TRAMOS[0][2]
    for ini, fin, g0, g1 in ORBITA_TRAMOS:
        if f >= ini:
            grados = g0 + (g1 - g0) * muy_suave(tramo(f, ini, fin))
    return grados


def camara_en(f, robot_pos):
    """Posición de la cámara y punto al que mira en el fotograma f."""
    azimut = math.radians(AZIMUT_INICIAL + azimut_camara(f))
    # Alejamiento y altura: máximos a mitad de la caminata; bajos y cerca durante el saludo; 0 en los extremos
    arco_medio = min(1.0, math.sin(math.pi * tramo(f, 1, 110)) ** 2
                     + 0.35 * math.sin(math.pi * tramo(f, 96, FRAMES_TOTALES)) ** 2)
    distancia = DISTANCIA_CERCA + (DISTANCIA_LEJOS - DISTANCIA_CERCA) * arco_medio
    altura = (ALTURA_BAJA + (ALTURA_ALTA - ALTURA_BAJA) * (arco_medio ** 1.3)
              + 0.12 * math.sin(3 * math.pi * (f - 1) / (FRAMES_TOTALES - 1)))
    # Al principio y al final el objetivo se desplaza hacia el panel para encuadrar robot + imagen
    peso_panel = 0.5 * (1 - muy_suave(tramo(f, 1, 50))) + 0.5 * muy_suave(tramo(f, 168, 190))
    centro_panel = POS_PANEL + Vector((0, 0, 1.2))
    objetivo = robot_pos + Vector((0, 0, 1.05))
    objetivo = objetivo.lerp(centro_panel, peso_panel)
    pos = objetivo + Vector((distancia * math.cos(azimut), distancia * math.sin(azimut), 0))
    pos.z = ALTO_PLATO + altura
    return pos, objetivo


def animar(articulaciones, camara):
    escena = bpy.context.scene
    euler_previo = None
    for f in range(1, FRAMES_TOTALES + 1):
        p = pose(f)
        for nombre, (loc, rot) in p.items():
            obj = articulaciones[nombre]
            obj.location = loc
            obj.rotation_euler = [math.radians(v) for v in rot]
            obj.keyframe_insert("location", frame=f)
            obj.keyframe_insert("rotation_euler", frame=f)
        robot_pos = Vector(p["raiz"][0])
        pos, objetivo = camara_en(f, robot_pos)
        camara.location = pos
        e = (objetivo - pos).to_track_quat("-Z", "Y").to_euler()
        if euler_previo is not None:
            e.make_compatible(euler_previo)
        euler_previo = e.copy()
        camara.rotation_euler = e
        camara.keyframe_insert("location", frame=f)
        camara.keyframe_insert("rotation_euler", frame=f)
    # Interpolación lineal entre claves (hay una por fotograma: sin rebotes de Bézier)
    for obj in list(articulaciones.values()) + [camara]:
        if obj.animation_data and obj.animation_data.action:
            for curva in obj.animation_data.action.fcurves:
                for k in curva.keyframe_points:
                    k.interpolation = "LINEAR"
    escena.frame_set(1)


def crear_camara():
    datos = bpy.data.cameras.new("Camara")
    datos.lens = FOCAL_MM
    datos.sensor_width = 36
    datos.clip_end = 200
    cam = bpy.data.objects.new("Camara", datos)
    bpy.context.scene.collection.objects.link(cam)
    bpy.context.scene.camera = cam
    return cam


# ---------------------------------------------------------------------------
# Render
# ---------------------------------------------------------------------------
def eevee_disponible():
    """Prueba EEVEE en un subproceso con tiempo límite. En servidores sin GPU/pantalla
    Blender puede quedarse colgado creando el contexto OpenGL; así no bloqueamos el render."""
    sonda = os.path.join(DIR_RENDER, "_sonda_eevee.png")
    if os.path.exists(sonda):
        os.remove(sonda)
    codigo = ("import bpy;s=bpy.context.scene;s.render.engine='BLENDER_EEVEE_NEXT';"
              "s.render.resolution_x=64;s.render.resolution_y=36;"
              "s.render.filepath=%r;bpy.ops.render.render(write_still=True)" % sonda)
    try:
        subprocess.run([bpy.app.binary_path, "-b", "--factory-startup", "--python-expr", codigo],
                       stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=45)
    except subprocess.TimeoutExpired:
        return False
    ok = os.path.exists(sonda)
    if ok:
        os.remove(sonda)
    return ok


def configurar_render(opciones, resolucion, muestras):
    escena = bpy.context.scene
    motores = [e.identifier for e in bpy.types.RenderSettings.bl_rna.properties["engine"].enum_items]
    eevee = "BLENDER_EEVEE_NEXT" if "BLENDER_EEVEE_NEXT" in motores else "BLENDER_EEVEE"
    motor = opciones["motor"]
    if motor == "auto":
        if opciones["modo"] == "blend":
            motor = "eevee"       # el .blend se abrirá con interfaz gráfica
        else:
            print("[inesIA] Probando EEVEE en esta máquina (máx. 45 s)…", flush=True)
            motor = "eevee" if eevee_disponible() else "cycles"
            print("[inesIA] Motor elegido: %s" % motor, flush=True)

    if motor == "eevee":
        escena.render.engine = eevee
        ev = escena.eevee
        ev.taa_render_samples = muestras
        for attr, valor in (("use_shadows", True), ("use_raytracing", True), ("use_gtao", True),
                            ("shadow_ray_count", 2), ("shadow_step_count", 8)):
            if hasattr(ev, attr):
                setattr(ev, attr, valor)
    else:
        escena.render.engine = "CYCLES"
        cy = escena.cycles
        cy.device = "CPU"
        cy.samples = muestras
        cy.use_adaptive_sampling = True
        cy.seed = 0                      # determinista
        cy.max_bounces = 6
        cy.use_denoising = True
        try:
            cy.denoiser = "OPENIMAGEDENOISE"
        except TypeError:
            pass
    escena.render.resolution_x, escena.render.resolution_y = resolucion
    escena.render.resolution_percentage = 100
    escena.render.fps = FPS
    escena.frame_start, escena.frame_end = 1, FRAMES_TOTALES
    escena.render.image_settings.file_format = "PNG"
    escena.render.image_settings.color_mode = "RGB"
    escena.render.film_transparent = False
    # "Standard": los colores de marca y la imagen del panel se ven tal cual (Filmic/AgX los desaturan).
    escena.view_settings.view_transform = "Standard"
    escena.view_settings.look = "None"
    escena.view_settings.exposure = 0.0
    escena.view_settings.gamma = 1.0
    return motor


def renderizar_frames(frames, plantilla):
    escena = bpy.context.scene
    tiempos = []
    for f in frames:
        escena.frame_set(f)
        escena.render.filepath = plantilla % f
        t0 = time.time()
        bpy.ops.render.render(write_still=True)
        dt = time.time() - t0
        tiempos.append((f, dt))
        print("[inesIA] Fotograma %d → %s (%.1f s)" % (f, escena.render.filepath, dt), flush=True)
    return tiempos


def main():
    opciones = leer_argumentos()
    limpiar_escena()
    escena = bpy.context.scene
    escena.render.fps = FPS
    escena.frame_start, escena.frame_end = 1, FRAMES_TOTALES

    crear_mundo()
    crear_plato()
    crear_panel_imagen()
    articulaciones = crear_robot()
    crear_luces()
    camara = crear_camara()
    animar(articulaciones, camara)

    modo = opciones["modo"]
    os.makedirs(DIR_RENDER, exist_ok=True)
    if modo == "blend":
        configurar_render(opciones, opciones["resolucion"] or RESOLUCION_SECUENCIA, opciones["muestras"] or 32)
        destino = os.path.join(DIR_PROYECTO, "robot-inesia.blend")
        bpy.ops.wm.save_as_mainfile(filepath=destino)
        print("[inesIA] Guardado %s" % destino)
        return

    if modo == "preview":
        resolucion = opciones["resolucion"] or RESOLUCION_PREVIEW
        motor = configurar_render(opciones, resolucion, opciones["muestras"] or 32)
        frames = FRAMES_PREVIEW
        plantilla = os.path.join(DIR_RENDER, "preview-%04d.png")
    else:
        resolucion = opciones["resolucion"] or RESOLUCION_SECUENCIA
        motor = configurar_render(opciones, resolucion, opciones["muestras"] or 32)
        ini, fin = opciones["frames"] or (1, FRAMES_TOTALES)
        frames = range(max(1, ini), min(FRAMES_TOTALES, fin) + 1)
        os.makedirs(os.path.join(DIR_RENDER, "frames"), exist_ok=True)
        plantilla = os.path.join(DIR_RENDER, "frames", "frame_%04d.png")

    t0 = time.time()
    tiempos = renderizar_frames(frames, plantilla)
    resumen = os.path.join(DIR_RENDER, "tiempos-%s.txt" % modo)
    with open(resumen, "w", encoding="utf-8") as fh:
        fh.write("motor=%s resolucion=%dx%d muestras=%s\n" % (
            motor, resolucion[0], resolucion[1], opciones["muestras"] or 32))
        for f, dt in tiempos:
            fh.write("frame %d: %.1f s\n" % (f, dt))
        fh.write("total: %.1f s\n" % (time.time() - t0))
    print("[inesIA] Hecho. Tiempos en %s" % resumen)


if __name__ == "__main__":
    main()
