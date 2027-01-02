import bpy
import math
import os
import random
from mathutils import Vector

# Mystery Unlocked: isolated 3D proof-of-concept.
# Creates a short, original, cinematic ghost-ship shot.
# This script writes only to output/3d-test and never uploads anything.

ROOT = os.getcwd()
OUT_DIR = os.path.join(ROOT, "output", "3d-test")
os.makedirs(OUT_DIR, exist_ok=True)
FRAME_DIR = os.path.join(OUT_DIR, "frames")
os.makedirs(FRAME_DIR, exist_ok=True)
FRAME_PREFIX = os.path.join(FRAME_DIR, "frame_")

bpy.ops.object.select_all(action="SELECT")
bpy.ops.object.delete(use_global=False)

def material(name, color, metallic=0.0, roughness=0.5, emission=None, emission_strength=0.0):
    mat = bpy.data.materials.new(name)
    mat.diffuse_color = (*color, 1.0)
    mat.use_nodes = True
    bsdf = mat.node_tree.nodes.get("Principled BSDF")
    bsdf.inputs["Base Color"].default_value = (*color, 1.0)
    bsdf.inputs["Metallic"].default_value = metallic
    bsdf.inputs["Roughness"].default_value = roughness
    if emission:
        bsdf.inputs["Emission Color"].default_value = (*emission, 1.0)
        bsdf.inputs["Emission Strength"].default_value = emission_strength
    return mat

hull_mat = material("Midnight blue painted steel", (0.018, 0.055, 0.085), 0.72, 0.3)
deck_mat = material("Weathered dark deck", (0.12, 0.105, 0.075), 0.15, 0.78)
upper_mat = material("Old ivory superstructure", (0.55, 0.49, 0.34), 0.18, 0.48)
rust_mat = material("Faded rust red funnels", (0.28, 0.055, 0.025), 0.35, 0.42)
window_mat = material("Warm cabin lights", (0.8, 0.38, 0.08), 0.1, 0.25, (1.0, 0.24, 0.035), 3.0)
ocean_mat = material("Deep Atlantic", (0.006, 0.035, 0.065), 0.32, 0.24)
moon_mat = material("Cold moon", (0.55, 0.72, 0.9), 0.0, 0.3, (0.35, 0.55, 0.85), 2.0)

def cube(name, location, scale, mat, bevel=0.0):
    bpy.ops.mesh.primitive_cube_add(size=1, location=location)
    obj = bpy.context.object
    obj.name = name
    obj.dimensions = scale
    bpy.ops.object.transform_apply(location=False, rotation=False, scale=True)
    obj.data.materials.append(mat)
    if bevel:
        mod = obj.modifiers.new("Soft worn edges", "BEVEL")
        mod.width = bevel
        mod.segments = 3
        obj.modifiers.new("Weighted corner normals", "WEIGHTED_NORMAL")
    return obj

def cylinder(name, location, radius, depth, mat, vertices=24):
    bpy.ops.mesh.primitive_cylinder_add(vertices=vertices, radius=radius, depth=depth, location=location)
    obj = bpy.context.object
    obj.name = name
    obj.data.materials.append(mat)
    bevel = obj.modifiers.new("Rounded rim", "BEVEL")
    bevel.width = 0.08
    bevel.segments = 2
    return obj

# Ship hull and deck.
hull = cube("SS Cyclops - long steel hull", (0, 0, 1.45), (17.0, 3.3, 2.0), hull_mat, 0.38)
deck = cube("Main deck", (0, 0, 2.48), (15.8, 3.0, 0.22), deck_mat, 0.12)

# Bow and stern raised sections.
cube("Forward deckhouse", (5.1, 0, 3.0), (3.2, 2.5, 0.95), upper_mat, 0.12)
cube("Bridge", (5.6, 0, 4.0), (2.1, 2.2, 1.15), upper_mat, 0.1)
cube("Rear deckhouse", (-5.2, 0, 3.05), (3.0, 2.5, 0.9), upper_mat, 0.12)

# Cargo holds and hatch covers.
for i, x in enumerate((-2.8, 0.0, 2.7)):
    cube("Cargo hold %02d" % i, (x, 0, 3.0), (2.2, 2.35, 0.72), hull_mat, 0.1)

# Two distinctive funnels.
for i, x in enumerate((-3.7, 1.8)):
    cylinder("Funnel %02d" % i, (x, 0.15, 4.0), 0.48, 2.0, rust_mat, 32)
    cylinder("Funnel cap %02d" % i, (x, 0.15, 5.03), 0.53, 0.18, hull_mat, 32)

# Masts and crossbars.
for x in (-6.5, 5.8):
    cylinder("Mast", (x, 0, 5.0), 0.075, 4.0, deck_mat, 12)
    cube("Mast crossbar", (x, 0, 5.7), (1.8, 0.08, 0.08), deck_mat, 0.02)

# Small warm portholes along the visible side.
for x in [i * 1.35 - 7.0 for i in range(11)]:
    bpy.ops.mesh.primitive_uv_sphere_add(segments=12, ring_count=8, radius=0.12, location=(x, -1.68, 2.0))
    p = bpy.context.object
    p.name = "Porthole"
    p.scale = (1.0, 0.25, 1.0)
    p.data.materials.append(window_mat)

# Animated procedural ocean.
bpy.ops.mesh.primitive_plane_add(size=200, location=(0, 0, 0.15))
water = bpy.context.object
water.name = "Atlantic Ocean - animated waves"
water.data.materials.append(ocean_mat)
ocean = water.modifiers.new("Rolling ocean swell", "OCEAN")
ocean.geometry_mode = "GENERATE"
ocean.resolution = 8
ocean.viewport_resolution = 8
ocean.spatial_size = 70
ocean.wave_scale = 1.45
ocean.choppiness = 1.1
ocean.wind_velocity = 18
ocean.time = 1.0
ocean.keyframe_insert(data_path="time", frame=1)
ocean.time = 3.0
ocean.keyframe_insert(data_path="time", frame=73)

# Moon and atmospheric lighting.
bpy.ops.mesh.primitive_uv_sphere_add(segments=32, ring_count=16, radius=3.0, location=(-24, 25, 29))
moon = bpy.context.object
moon.name = "Moon behind storm clouds"
moon.data.materials.append(moon_mat)

world = bpy.data.worlds.new("Midnight Atlantic atmosphere") if not bpy.data.worlds else bpy.data.worlds[0]
bpy.context.scene.world = world
world.use_nodes = True
nodes = world.node_tree.nodes
nodes.clear()
bg = nodes.new("ShaderNodeBackground")
bg.inputs["Color"].default_value = (0.006, 0.018, 0.04, 1)
bg.inputs["Strength"].default_value = 0.22
vol = nodes.new("ShaderNodeVolumePrincipled")
vol.inputs["Density"].default_value = 0.008
vol.inputs["Anisotropy"].default_value = 0.55
output = nodes.new("ShaderNodeOutputWorld")
world.node_tree.links.new(bg.outputs["Background"], output.inputs["Surface"])
world.node_tree.links.new(vol.outputs["Volume"], output.inputs["Volume"])

def area_light(name, location, energy, color, size):
    data = bpy.data.lights.new(name, "AREA")
    data.energy = energy
    data.color = color
    data.shape = "DISK"
    data.size = size
    obj = bpy.data.objects.new(name, data)
    bpy.context.collection.objects.link(obj)
    obj.location = location
    direction = Vector((0, 0, 1.8)) - obj.location
    obj.rotation_euler = direction.to_track_quat("-Z", "Y").to_euler()
    return obj

area_light("Cold moon key light", (1, -12, 22), 4200, (0.34, 0.55, 0.85), 18)
area_light("Blue stern rim light", (-12, 8, 12), 3000, (0.12, 0.35, 0.8), 12)
area_light("Soft warm deck light", (8, -4, 9), 650, (1.0, 0.45, 0.18), 7)

# Camera moves slowly toward the ship while drifting sideways.
bpy.ops.object.camera_add(location=(23, -31, 14))
camera = bpy.context.object
camera.name = "Cinematic tracking camera"
target = Vector((0, 0, 2.3))
camera.rotation_euler = (target - camera.location).to_track_quat("-Z", "Y").to_euler()
bpy.context.scene.camera = camera
camera.data.lens = 42
camera.location = (25, -34, 15)
camera.keyframe_insert(data_path="location", frame=1)
camera.location = (19, -29, 12.5)
camera.keyframe_insert(data_path="location", frame=73)
for frame in (1, 73):
    camera.rotation_euler = (target - camera.location).to_track_quat("-Z", "Y").to_euler()
    camera.keyframe_insert(data_path="rotation_euler", frame=frame)

# Scene and render settings.
scene = bpy.context.scene
scene.frame_start = 1
scene.frame_end = 72
scene.render.engine = "BLENDER_EEVEE_NEXT" if "BLENDER_EEVEE_NEXT" in bpy.types.RenderSettings.bl_rna.properties["engine"].enum_items.keys() else "BLENDER_EEVEE"
scene.render.resolution_x = 960
scene.render.resolution_y = 540
scene.render.resolution_percentage = 75
scene.render.fps = 24
scene.render.image_settings.file_format = "PNG"
scene.render.image_settings.color_mode = "RGB"
scene.render.filepath = FRAME_PREFIX
scene.render.use_file_extension = True
scene.render.film_transparent = False
scene.render.image_settings.color_mode = "RGB"
scene.render.resolution_percentage = 75
scene.render.engine = scene.render.engine
scene.view_settings.view_transform = "AgX" if "AgX" in [item.name for item in bpy.types.ColorManagedViewSettings.bl_rna.properties["view_transform"].enum_items] else "Standard"
scene.camera.data.dof.use_dof = True
scene.camera.data.dof.focus_object = hull
scene.camera.data.dof.aperture_fstop = 8.0

# Keep animation smooth and deterministic.
for obj in (camera, water):
    if obj.animation_data and obj.animation_data.action:
        for fcurve in obj.animation_data.action.fcurves:
            for key in fcurve.keyframe_points:
                key.interpolation = "BEZIER"

scene.frame_set(1)
print("Rendering original SS Cyclops 3D frames to:", FRAME_DIR)
bpy.ops.render.render(animation=True)
print("3D TEST FRAME RENDER COMPLETE:", FRAME_DIR)
