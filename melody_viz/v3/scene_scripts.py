"""Blender Python scripts to be executed via MCP/socket on Project B.

Each function returns a code string that runs inside Blender's Python interpreter.
"""

import json
from pathlib import Path


def script_clear_scene() -> str:
    """Remove all objects and data from the scene for a clean start."""
    return '''
import bpy

# Remove all objects
bpy.ops.object.select_all(action='SELECT')
bpy.ops.object.delete(use_global=True)

# Remove orphan data
for block_type in [bpy.data.meshes, bpy.data.curves, bpy.data.materials,
                   bpy.data.cameras, bpy.data.lights, bpy.data.images,
                   bpy.data.actions]:
    for block in block_type:
        if block.users == 0:
            block_type.remove(block)

# Remove non-default collections
for coll in list(bpy.data.collections):
    bpy.data.collections.remove(coll)

# Remove sequencer strips
scene = bpy.context.scene
if scene.sequence_editor:
    for seq in list(scene.sequence_editor.sequences):
        scene.sequence_editor.sequences.remove(seq)

print("Scene cleared")
'''


def script_setup_render(frame_end: int = 1900, fps: int = 60) -> str:
    """Configure render settings to match Project A."""
    return f'''
import bpy

scene = bpy.context.scene
scene.frame_start = 1
scene.frame_end = {int(frame_end)}
scene.render.fps = {int(fps)}
scene.render.engine = 'CYCLES'
scene.render.resolution_x = 1080
scene.render.resolution_y = 1920
scene.render.resolution_percentage = 100
scene.render.film_transparent = False

# Cycles settings
scene.cycles.samples = 128
scene.cycles.use_denoising = True

# Sync mode for audio
scene.sync_mode = 'AUDIO_SYNC'

print("Render settings configured: 1080x1920, {int(fps)}fps, Cycles, 1-{int(frame_end)} frames")
'''


def script_import_svg(svg_path: str, collection_name: str) -> str:
    """Import an SVG file and move objects to a named collection."""
    return f'''
import bpy

# Create target collection
target_coll = bpy.data.collections.new("{collection_name}")
bpy.context.scene.collection.children.link(target_coll)

# Import SVG
bpy.ops.import_curve.svg(filepath=r"{svg_path}")

# The SVG import creates a collection named after the file
# Find newly imported objects (they'll be in a new collection)
imported_coll = None
for coll in bpy.data.collections:
    if coll.name != "{collection_name}" and coll.name not in [c.name for c in bpy.context.scene.collection.children if c != target_coll]:
        # Check if this collection was just created by the import
        if any(obj.type == 'CURVE' for obj in coll.objects):
            imported_coll = coll
            break

# If SVG import created its own collection, move objects to our target
if imported_coll and imported_coll != target_coll:
    for obj in list(imported_coll.objects):
        imported_coll.objects.unlink(obj)
        target_coll.objects.link(obj)
    bpy.data.collections.remove(imported_coll)
else:
    # Objects might be in scene root
    for obj in list(bpy.context.scene.collection.objects):
        if obj.type == 'CURVE':
            bpy.context.scene.collection.objects.unlink(obj)
            target_coll.objects.link(obj)

# Scale all imported curves to 20.88
for obj in target_coll.objects:
    obj.scale = (20.88, 20.88, 20.88)
    obj.select_set(True)
    bpy.context.view_layer.objects.active = obj

# Apply scale
bpy.ops.object.transform_apply(location=False, rotation=False, scale=True)
bpy.ops.object.select_all(action='DESELECT')

count = len(target_coll.objects)
print(f"Imported {{count}} objects into {collection_name} (scaled 20.88x)")
'''


def script_import_noteheads_svg(svg_path: str) -> str:
    """Import NoteHeads SVG with proper collection setup."""
    return f'''
import bpy

svg_path = r"{svg_path}"
coll_name = "NoteHeads"

# Create collection
nh_coll = bpy.data.collections.new(coll_name)
bpy.context.scene.collection.children.link(nh_coll)

# Track existing collections before import
existing_colls = set(c.name for c in bpy.data.collections)

# Import SVG
bpy.ops.import_curve.svg(filepath=svg_path)

# Find the newly created SVG collection
new_colls = [c for c in bpy.data.collections if c.name not in existing_colls and c.name != coll_name]

for nc in new_colls:
    for obj in list(nc.objects):
        nc.objects.unlink(obj)
        nh_coll.objects.link(obj)
    bpy.data.collections.remove(nc)

# Also check scene root for loose curves
for obj in list(bpy.context.scene.collection.objects):
    if obj.type == 'CURVE' and len(obj.users_collection) == 1:
        bpy.context.scene.collection.objects.unlink(obj)
        nh_coll.objects.link(obj)

# Apply uniform scale of 20.88
for obj in nh_coll.objects:
    obj.scale = (20.88, 20.88, 20.88)

bpy.ops.object.select_all(action='DESELECT')
for obj in nh_coll.objects:
    obj.select_set(True)
bpy.context.view_layer.objects.active = list(nh_coll.objects)[0] if nh_coll.objects else None
if bpy.context.view_layer.objects.active:
    bpy.ops.object.transform_apply(location=False, rotation=False, scale=True)
bpy.ops.object.select_all(action='DESELECT')

print(f"NoteHeads: {{len(nh_coll.objects)}} curves imported and scaled")
'''


def script_import_rest_svg(svg_path: str) -> str:
    """Import Rest SVG (note symbols + lines) into NoteSymbles and NoteLines collections."""
    return f'''
import bpy
from mathutils import Vector

svg_path = r"{svg_path}"

# Create collections
ns_coll = bpy.data.collections.new("NoteSymbles")
bpy.context.scene.collection.children.link(ns_coll)
nl_coll = bpy.data.collections.new("NoteLines")
bpy.context.scene.collection.children.link(nl_coll)

existing_colls = set(c.name for c in bpy.data.collections)

bpy.ops.import_curve.svg(filepath=svg_path)

new_colls = [c for c in bpy.data.collections if c.name not in existing_colls
             and c.name not in ("NoteSymbles", "NoteLines")]
imported_objs = []
for nc in new_colls:
    for obj in list(nc.objects):
        nc.objects.unlink(obj)
        imported_objs.append(obj)
    bpy.data.collections.remove(nc)

for obj in list(bpy.context.scene.collection.objects):
    if obj.type == 'CURVE' and obj not in imported_objs:
        if len(obj.users_collection) <= 1:
            bpy.context.scene.collection.objects.unlink(obj)
            imported_objs.append(obj)

# Separate the widest curve as NoteLines (the staff lines span the full width)
widest = None
widest_width = 0
for obj in imported_objs:
    obj.scale = (20.88, 20.88, 20.88)
    # Compute approximate width from bounding box
    bb = [Vector(corner) for corner in obj.bound_box]
    width = max(v.x for v in bb) - min(v.x for v in bb)
    if width > widest_width:
        widest_width = width
        widest = obj

for obj in imported_objs:
    if obj == widest:
        nl_coll.objects.link(obj)
    else:
        ns_coll.objects.link(obj)

# Apply scale
bpy.ops.object.select_all(action='DESELECT')
all_objs = list(ns_coll.objects) + list(nl_coll.objects)
for obj in all_objs:
    obj.select_set(True)
if all_objs:
    bpy.context.view_layer.objects.active = all_objs[0]
    bpy.ops.object.transform_apply(location=False, rotation=False, scale=True)
bpy.ops.object.select_all(action='DESELECT')

print(f"NoteSymbles: {{len(ns_coll.objects)}} | NoteLines: {{len(nl_coll.objects)}}")
'''


def script_create_dynamic_score_layout(layout_spec: dict) -> str:
    """Create a procedural score layout from MIDI-derived note positions."""
    layout_json = json.dumps(layout_spec)
    template = '''
import bpy
import json
from mathutils import Vector

layout = json.loads(r"""__LAYOUT_JSON__""")
scene_root = bpy.context.scene.collection

def ensure_collection(name):
    coll = bpy.data.collections.get(name)
    if coll:
        return coll
    coll = bpy.data.collections.new(name)
    scene_root.children.link(coll)
    return coll

def make_curve_line(name, x0, x1, y):
    curve_data = bpy.data.curves.new(name, type='CURVE')
    curve_data.dimensions = '3D'
    spline = curve_data.splines.new('POLY')
    spline.points.add(1)
    spline.points[0].co = (x0, y, 0.0, 1.0)
    spline.points[1].co = (x1, y, 0.0, 1.0)
    curve_data.bevel_depth = 0.0025
    curve_data.resolution_u = 2
    return bpy.data.objects.new(name, curve_data)

nh_coll = ensure_collection("NoteHeads")
ns_coll = ensure_collection("NoteSymbles")
nl_coll = ensure_collection("NoteLines")

for staff in layout["staff_lines"]:
    for idx, y in enumerate(staff["ys"]):
        obj = make_curve_line(f"{staff['staff']}_Line_{idx}", staff["x_start"], staff["x_end"], y)
        nl_coll.objects.link(obj)

template = None
for idx, item in enumerate(layout["noteheads"]):
    if template is None:
        bpy.ops.curve.primitive_bezier_circle_add(
            radius=item["radius"],
            location=(item["x"], item["y"], 0.0),
            rotation=(0.0, 0.0, item["rotation"]),
        )
        obj = bpy.context.active_object
        obj.data.resolution_u = 24
        obj.data.fill_mode = 'FULL'
        template = obj
    else:
        obj = template.copy()
        obj.data = template.data
        obj.location = (item["x"], item["y"], 0.0)
        obj.rotation_euler = (0.0, 0.0, item["rotation"])
    obj.name = item["name"]
    obj.scale = (item["scale_x"], item["scale_y"], 1.0)
    if obj.name in scene_root.objects:
        scene_root.objects.unlink(obj)
    nh_coll.objects.link(obj)

bpy.ops.object.select_all(action='DESELECT')
print(json.dumps({
    "noteheads": len(nh_coll.objects),
    "note_lines": len(nl_coll.objects),
    "note_symbols": len(ns_coll.objects),
    "x_span": [layout["x_start"], layout["x_end"]],
}))
'''
    return template.replace("__LAYOUT_JSON__", layout_json)


def script_create_materials() -> str:
    """Create all materials matching Project A's material system."""
    return '''
import bpy

def make_energy_trail():
    """Emission-only material for projectiles — strong glow for bloom visibility."""
    mat = bpy.data.materials.new("Engery Trail")
    mat.use_nodes = True
    nodes = mat.node_tree.nodes
    links = mat.node_tree.links
    nodes.clear()

    output = nodes.new("ShaderNodeOutputMaterial")
    emission = nodes.new("ShaderNodeEmission")
    emission.inputs["Color"].default_value = (1.0, 0.6, 0.1, 1.0)
    emission.inputs["Strength"].default_value = 50.0
    links.new(emission.outputs[0], output.inputs[0])
    return mat

def make_noteheads():
    """Complex glowing material for note heads (Glossy + Gradient + Emission)."""
    mat = bpy.data.materials.new("NoteHeads")
    mat.use_nodes = True
    nodes = mat.node_tree.nodes
    links = mat.node_tree.links
    nodes.clear()

    output = nodes.new("ShaderNodeOutputMaterial")
    mix = nodes.new("ShaderNodeMixShader")
    glossy = nodes.new("ShaderNodeBsdfGlossy")
    emission = nodes.new("ShaderNodeEmission")
    gradient = nodes.new("ShaderNodeTexGradient")
    ramp = nodes.new("ShaderNodeValToRGB")
    math_node = nodes.new("ShaderNodeMath")

    glossy.inputs["Color"].default_value = (0.8, 0.6, 1.0, 1.0)
    glossy.inputs["Roughness"].default_value = 0.1
    emission.inputs["Color"].default_value = (0.9, 0.7, 1.0, 1.0)
    emission.inputs["Strength"].default_value = 3.0

    ramp.color_ramp.elements[0].color = (0.0, 0.0, 0.0, 1.0)
    ramp.color_ramp.elements[1].color = (1.0, 1.0, 1.0, 1.0)

    math_node.operation = 'MULTIPLY'
    math_node.inputs[1].default_value = 0.5

    links.new(gradient.outputs["Fac"], ramp.inputs["Fac"])
    links.new(ramp.outputs["Color"], math_node.inputs[0])
    links.new(math_node.outputs[0], mix.inputs["Fac"])
    links.new(glossy.outputs[0], mix.inputs[1])
    links.new(emission.outputs[0], mix.inputs[2])
    links.new(mix.outputs[0], output.inputs[0])
    return mat

def make_note_assets():
    """Glossy material for note symbols and staff lines."""
    mat = bpy.data.materials.new("Note Assets")
    mat.use_nodes = True
    nodes = mat.node_tree.nodes
    links = mat.node_tree.links
    nodes.clear()

    output = nodes.new("ShaderNodeOutputMaterial")
    glossy = nodes.new("ShaderNodeBsdfGlossy")
    glossy.inputs["Color"].default_value = (0.7, 0.7, 0.75, 1.0)
    glossy.inputs["Roughness"].default_value = 0.2
    links.new(glossy.outputs[0], output.inputs[0])
    return mat

def make_ground_plane():
    """Diffuse + Glossy mixed material for the ground plane."""
    mat = bpy.data.materials.new("Ground Plane")
    mat.use_nodes = True
    nodes = mat.node_tree.nodes
    links = mat.node_tree.links
    nodes.clear()

    output = nodes.new("ShaderNodeOutputMaterial")
    mix = nodes.new("ShaderNodeMixShader")
    diffuse = nodes.new("ShaderNodeBsdfDiffuse")
    glossy = nodes.new("ShaderNodeBsdfGlossy")

    diffuse.inputs["Color"].default_value = (0.02, 0.02, 0.03, 1.0)
    glossy.inputs["Color"].default_value = (0.05, 0.05, 0.08, 1.0)
    glossy.inputs["Roughness"].default_value = 0.3
    mix.inputs["Fac"].default_value = 0.3

    links.new(diffuse.outputs[0], mix.inputs[1])
    links.new(glossy.outputs[0], mix.inputs[2])
    links.new(mix.outputs[0], output.inputs[0])
    return mat

make_energy_trail()
make_noteheads()
make_note_assets()
make_ground_plane()

print("Created 4 materials: Engery Trail, NoteHeads, Note Assets, Ground Plane")
'''


def script_assign_materials() -> str:
    """Assign materials to the appropriate collections."""
    return '''
import bpy

nh_mat = bpy.data.materials.get("NoteHeads")
na_mat = bpy.data.materials.get("Note Assets")

# Assign NoteHeads material
nh_coll = bpy.data.collections.get("NoteHeads")
if nh_coll and nh_mat:
    for obj in nh_coll.objects:
        if obj.type == 'CURVE':
            obj.data.materials.clear()
            obj.data.materials.append(nh_mat)

# Assign Note Assets material to NoteSymbles and NoteLines
for coll_name in ["NoteSymbles", "NoteLines"]:
    coll = bpy.data.collections.get(coll_name)
    if coll and na_mat:
        for obj in coll.objects:
            if obj.type == 'CURVE':
                obj.data.materials.clear()
                obj.data.materials.append(na_mat)

print("Materials assigned to all collections")
'''


def script_create_scene_objects() -> str:
    """Create Scene collection objects: Plane, Camera, CameraController, Lights."""
    return '''
import bpy
import math

scene_coll = bpy.data.collections.new("Scene")
bpy.context.scene.collection.children.link(scene_coll)

# Ground Plane
bpy.ops.mesh.primitive_plane_add(size=2, location=(0, 0, -0.0009))
plane = bpy.context.active_object
plane.name = "Plane"
plane.scale = (7.7118, 4.8411, 4.8411)
bpy.ops.object.transform_apply(location=False, rotation=False, scale=True)
gp_mat = bpy.data.materials.get("Ground Plane")
if gp_mat:
    plane.data.materials.append(gp_mat)
# Move to Scene collection
bpy.context.scene.collection.objects.unlink(plane)
scene_coll.objects.link(plane)

# Area Light
bpy.ops.object.light_add(type='AREA', location=(0, 0, 3))
area = bpy.context.active_object
area.name = "Area"
area.data.energy = 15
area.data.size = 5
bpy.context.scene.collection.objects.unlink(area)
scene_coll.objects.link(area)

# CameraController (Empty)
bpy.ops.object.empty_add(type='PLAIN_AXES', location=(0.824, 0, 0.693))
cam_ctrl = bpy.context.active_object
cam_ctrl.name = "CameraController"
bpy.context.scene.collection.objects.unlink(cam_ctrl)
scene_coll.objects.link(cam_ctrl)

# Camera
bpy.ops.object.camera_add(location=(0.935, -2.333, 1.504))
camera = bpy.context.active_object
camera.name = "Camera"
camera.data.lens = 50
camera.rotation_euler = (math.radians(71.05), math.radians(-7.39), math.radians(-16.10))
camera.parent = cam_ctrl
bpy.context.scene.collection.objects.unlink(camera)
scene_coll.objects.link(camera)

bpy.context.scene.camera = camera
bpy.ops.object.select_all(action='DESELECT')

print("Scene objects created: Plane, Area, CameraController, Camera")
'''


def script_fit_scene_span(x_min: float, x_max: float) -> str:
    """Resize and reposition the plane/light to cover the generated score width."""
    return f'''
import bpy

x_min = float({x_min})
x_max = float({x_max})
x_mid = (x_min + x_max) / 2.0
x_span = max(8.0, (x_max - x_min) + 6.0)

plane = bpy.data.objects.get("Plane")
if plane:
    plane.location.x = x_mid
    plane.scale = (x_span / 2.0, 4.8411, 4.8411)

area = bpy.data.objects.get("Area")
if area:
    area.location.x = x_mid
    area.location.z = 3.2
    area.data.size = max(5.0, x_span / 3.0)
    area.data.energy = max(15.0, x_span * 1.2)

print(f"Scene span fitted: x_min={{round(x_min, 3)}}, x_max={{round(x_max, 3)}}, x_span={{round(x_span, 3)}}")
'''


def script_create_projectiles() -> str:
    """Create ProjectileHead, ProjectileBottom, and Taper curve objects.

    Multi-point curves with taper for trail appearance, matching Project A's style.
    """
    return '''
import bpy
from mathutils import Vector

coll = bpy.data.collections.get("Collection")
if not coll:
    coll = bpy.data.collections.new("Collection")
    bpy.context.scene.collection.children.link(coll)

# --- Taper curve ---
taper_data = bpy.data.curves.new("Taper", type='CURVE')
taper_data.dimensions = '2D'
spline = taper_data.splines.new('BEZIER')
taper_points = [
    (0.0, 0.23, 0.0),
    (0.5, 0.15, 0.0),
    (1.0, 0.08, 0.0),
    (1.5, 0.03, 0.0),
    (2.0, 0.0, 0.0),
]
spline.bezier_points.add(len(taper_points) - 1)
for i, (x, y, z) in enumerate(taper_points):
    bp = spline.bezier_points[i]
    bp.co = Vector((x, y, z))
    bp.handle_left_type = 'AUTO'
    bp.handle_right_type = 'AUTO'

taper_obj = bpy.data.objects.new("Taper", taper_data)
coll.objects.link(taper_obj)

# --- Point Light ---
light_data = bpy.data.lights.new("Light", type='POINT')
light_data.energy = 1000
light_obj = bpy.data.objects.new("Light", light_data)
light_obj.location = (7, -2, 3)
coll.objects.link(light_obj)

def make_projectile(name):
    """Create a projectile as a short 4-point bezier with taper and bevel."""
    curve_data = bpy.data.curves.new(name, type='CURVE')
    curve_data.dimensions = '3D'
    curve_data.bevel_depth = 0.18
    curve_data.bevel_resolution = 6
    curve_data.taper_object = taper_obj
    et_mat = bpy.data.materials.get("Engery Trail")
    if et_mat:
        curve_data.materials.append(et_mat)
    sp = curve_data.splines.new('BEZIER')
    sp.bezier_points.add(3)
    trail_length = 0.8
    for i, bp in enumerate(sp.bezier_points):
        t = i / 3.0
        bp.co = Vector((-trail_length * (1 - t), 0, 0))
        bp.handle_left_type = 'AUTO'
        bp.handle_right_type = 'AUTO'
    obj = bpy.data.objects.new(name, curve_data)
    obj.scale = (0.35, 0.35, 0.35)
    coll.objects.link(obj)
    return obj

make_projectile("ProjectileHead")
make_projectile("ProjectileBottom")

bpy.ops.object.select_all(action='DESELECT')
print("Created Projectiles: ProjectileHead, ProjectileBottom, Taper, Light")
'''


def script_build_projectile_system(projectile_specs: dict) -> str:
    """Create bounce curves, duplicate projectiles for polyphony, and animate them."""
    specs_json = json.dumps(projectile_specs)
    template = '''
import bpy
import json
from mathutils import Vector

specs = json.loads(r"""__SPECS_JSON__""")

collection = bpy.data.collections.get("Collection")
if not collection:
    collection = bpy.data.collections.new("Collection")
    bpy.context.scene.collection.children.link(collection)

scene_root = bpy.context.scene.collection
balls_collection = bpy.data.collections.get("ReviewBalls")
if not balls_collection:
    balls_collection = bpy.data.collections.new("ReviewBalls")
    bpy.context.scene.collection.children.link(balls_collection)

def remove_object(name):
    obj = bpy.data.objects.get(name)
    if obj:
        bpy.data.objects.remove(obj, do_unlink=True)

def cleanup_previous_polyphony():
    for obj in list(bpy.data.objects):
        if obj.name.startswith("ProjectileHead") and obj.name != "ProjectileHead":
            bpy.data.objects.remove(obj, do_unlink=True)
        elif obj.name.startswith("ProjectileBottom") and obj.name != "ProjectileBottom":
            bpy.data.objects.remove(obj, do_unlink=True)
        elif obj.name.startswith("SimpleBounceCurveObject.005") and obj.name != "SimpleBounceCurveObject.005":
            bpy.data.objects.remove(obj, do_unlink=True)
        elif obj.name.startswith("SimpleBounceCurveObject.006") and obj.name != "SimpleBounceCurveObject.006":
            bpy.data.objects.remove(obj, do_unlink=True)
        elif obj.name.startswith("BallHead") or obj.name.startswith("BallBottom"):
            bpy.data.objects.remove(obj, do_unlink=True)

cleanup_previous_polyphony()

def ensure_projectile_instance(name, base_name):
    existing = bpy.data.objects.get(name)
    if existing:
        return existing

    base = bpy.data.objects.get(base_name)
    if not base:
        raise RuntimeError(f"Missing base projectile {{base_name}}")
    if name == base_name:
        return base

    obj = base.copy()
    obj.data = base.data.copy()
    obj.animation_data_clear()
    obj.name = name
    collection.objects.link(obj)
    return obj

def create_curve(curve_name, points):
    remove_object(curve_name)
    curve_data = bpy.data.curves.new(curve_name, type='CURVE')
    curve_data.dimensions = '3D'
    spline = curve_data.splines.new('BEZIER')
    spline.bezier_points.add(len(points) - 1)

    for idx, point in enumerate(points):
        bp = spline.bezier_points[idx]
        bp.co = Vector(point["co"])
        handle_type = point.get("handle_type", "AUTO")
        bp.handle_left_type = handle_type
        bp.handle_right_type = handle_type
        if "handle_left" in point:
            bp.handle_left = Vector(point["handle_left"])
        if "handle_right" in point:
            bp.handle_right = Vector(point["handle_right"])

    curve_obj = bpy.data.objects.new(curve_name, curve_data)
    scene_root.objects.link(curve_obj)
    return curve_obj

def apply_curve_modifier(projectile, curve_obj):
    for modifier in list(projectile.modifiers):
        if modifier.type == 'CURVE':
            projectile.modifiers.remove(modifier)
    modifier = projectile.modifiers.new("Curve", 'CURVE')
    modifier.object = curve_obj

def animate_projectile(projectile, motion_frames, spawn_frame, despawn_frame):
    if projectile.animation_data:
        projectile.animation_data_clear()

    projectile.location = (0.0, 0.0, 0.0)
    projectile.hide_viewport = True
    projectile.hide_render = True

    projectile.keyframe_insert(data_path="hide_viewport", frame=max(1, spawn_frame - 1))
    projectile.keyframe_insert(data_path="hide_render", frame=max(1, spawn_frame - 1))
    projectile.hide_viewport = False
    projectile.hide_render = False
    projectile.keyframe_insert(data_path="hide_viewport", frame=spawn_frame)
    projectile.keyframe_insert(data_path="hide_render", frame=spawn_frame)

    for frame_data in motion_frames:
        projectile.location = (frame_data["x"], 0.0, 0.0)
        projectile.keyframe_insert(data_path="location", index=0, frame=int(frame_data["frame"]))

    projectile.hide_viewport = False
    projectile.hide_render = False
    projectile.keyframe_insert(data_path="hide_viewport", frame=despawn_frame)
    projectile.keyframe_insert(data_path="hide_render", frame=despawn_frame)
    projectile.hide_viewport = True
    projectile.hide_render = True
    projectile.keyframe_insert(data_path="hide_viewport", frame=despawn_frame + 1)
    projectile.keyframe_insert(data_path="hide_render", frame=despawn_frame + 1)

    if projectile.animation_data and projectile.animation_data.action:
        for fcurve in projectile.animation_data.action.fcurves:
            for keyframe in fcurve.keyframe_points:
                if fcurve.data_path == "location" and fcurve.array_index == 0:
                    keyframe.interpolation = 'LINEAR'
                else:
                    keyframe.interpolation = 'CONSTANT'

def ensure_ball_material(name, rgba):
    material = bpy.data.materials.get(name)
    if material:
        return material
    material = bpy.data.materials.new(name)
    material.use_nodes = True
    nodes = material.node_tree.nodes
    links = material.node_tree.links
    nodes.clear()

    output = nodes.new("ShaderNodeOutputMaterial")
    emission = nodes.new("ShaderNodeEmission")
    emission.inputs["Color"].default_value = rgba
    emission.inputs["Strength"].default_value = 18.0
    links.new(emission.outputs[0], output.inputs[0])
    return material

def ensure_review_ball(name, staff):
    existing = bpy.data.objects.get(name)
    if existing:
        return existing

    bpy.ops.mesh.primitive_uv_sphere_add(radius=0.18, location=(0, 0, -100))
    ball = bpy.context.active_object
    ball.name = name
    ball.data.materials.clear()
    color = (0.95, 0.45, 1.0, 1.0) if staff == "treble" else (1.0, 0.72, 0.15, 1.0)
    ball.data.materials.append(ensure_ball_material(f"{name}_Mat", color))
    if ball.name in bpy.context.scene.collection.objects:
        bpy.context.scene.collection.objects.unlink(ball)
    balls_collection.objects.link(ball)
    return ball

def animate_ball(ball, keyframes, spawn_frame, despawn_frame):
    if ball.animation_data:
        ball.animation_data_clear()

    ball.hide_viewport = True
    ball.hide_render = True
    ball.keyframe_insert(data_path="hide_viewport", frame=max(1, spawn_frame - 1))
    ball.keyframe_insert(data_path="hide_render", frame=max(1, spawn_frame - 1))
    ball.hide_viewport = False
    ball.hide_render = False
    ball.keyframe_insert(data_path="hide_viewport", frame=spawn_frame)
    ball.keyframe_insert(data_path="hide_render", frame=spawn_frame)

    for frame_data in keyframes:
        ball.location = (
            frame_data["x"],
            frame_data["y"],
            frame_data["z"],
        )
        scale = frame_data.get("scale", 0.2)
        ball.scale = (scale, scale, scale)
        ball.keyframe_insert(data_path="location", frame=int(frame_data["frame"]))
        ball.keyframe_insert(data_path="scale", frame=int(frame_data["frame"]))

    ball.keyframe_insert(data_path="hide_viewport", frame=despawn_frame)
    ball.keyframe_insert(data_path="hide_render", frame=despawn_frame)
    ball.hide_viewport = True
    ball.hide_render = True
    ball.keyframe_insert(data_path="hide_viewport", frame=despawn_frame + 1)
    ball.keyframe_insert(data_path="hide_render", frame=despawn_frame + 1)

    if ball.animation_data and ball.animation_data.action:
        for fcurve in ball.animation_data.action.fcurves:
            for keyframe in fcurve.keyframe_points:
                if fcurve.data_path in {"location", "scale"}:
                    keyframe.interpolation = 'BEZIER'
                else:
                    keyframe.interpolation = 'CONSTANT'

animated = []
for projectile_spec in specs["projectiles"]:
    projectile = ensure_projectile_instance(
        projectile_spec["object_name"],
        projectile_spec["base_object"],
    )
    curve_obj = create_curve(projectile_spec["curve_name"], projectile_spec["curve_points"])
    apply_curve_modifier(projectile, curve_obj)
    animate_projectile(
        projectile,
        projectile_spec["motion_frames"],
        int(projectile_spec["spawn_frame"]),
        int(projectile_spec["despawn_frame"]),
    )
    animated.append({
        "object": projectile.name,
        "curve": curve_obj.name,
        "touchdowns": len(projectile_spec["touchdown_frames"]),
        "spawn_frame": projectile_spec["spawn_frame"],
        "despawn_frame": projectile_spec["despawn_frame"],
    })

review_balls = []
for ball_spec in specs.get("review_balls", []):
    review_ball = ensure_review_ball(ball_spec["name"], ball_spec["staff"])
    animate_ball(
        review_ball,
        ball_spec["keyframes"],
        int(ball_spec["spawn_frame"]),
        int(ball_spec["despawn_frame"]),
    )
    review_balls.append({
        "name": review_ball.name,
        "spawn_frame": ball_spec["spawn_frame"],
        "despawn_frame": ball_spec["despawn_frame"],
        "keyframes": len(ball_spec["keyframes"]),
    })

print(json.dumps({"animated": animated, "review_balls": review_balls, "count": len(animated)}))
'''
    return template.replace("__SPECS_JSON__", specs_json)


def script_create_bounce_curves(notehead_positions: list) -> str:
    """Generate bounce curves that touch down at each note head position.

    Args:
        notehead_positions: list of dicts with 'x', 'y' keys for each note head.
                           Sorted by x (left to right).
    """
    positions_json = json.dumps(notehead_positions)
    return f'''
import bpy
from mathutils import Vector
import json
import math

positions = json.loads('{positions_json}')

def create_bounce_curve(name, hit_positions, y_offset=0.0, bounce_height=0.5):
    """Create a bezier curve that bounces between note positions.

    Each bounce is a parabolic arc:
      - ground touch at each hit_position.x
      - peak at bounce_height between touches
    """
    curve_data = bpy.data.curves.new(name, type='CURVE')
    curve_data.dimensions = '3D'
    spline = curve_data.splines.new('BEZIER')

    # Start with approach arc from off-screen left
    first_x = hit_positions[0]['x'] if hit_positions else 0
    points = []

    # Initial high point (approach)
    points.append({{
        'co': (first_x - 1.5, hit_positions[0]['y'] + y_offset, bounce_height * 1.2),
        'type': 'AUTO'
    }})
    # Approach descent
    points.append({{
        'co': (first_x - 0.5, hit_positions[0]['y'] + y_offset, bounce_height * 0.6),
        'type': 'AUTO'
    }})

    for i, pos in enumerate(hit_positions):
        x = pos['x']
        y = pos['y'] + y_offset

        # Ground touch point
        points.append({{'co': (x, y, 0.0), 'type': 'AUTO'}})

        # Arc to next note (if not last)
        if i < len(hit_positions) - 1:
            next_x = hit_positions[i + 1]['x']
            next_y = hit_positions[i + 1]['y'] + y_offset
            mid_x = (x + next_x) / 2
            mid_y = (y + next_y) / 2
            # Height proportional to horizontal distance
            dist = next_x - x
            h = min(bounce_height, max(0.05, dist * 0.3))
            points.append({{'co': (mid_x, mid_y, h), 'type': 'AUTO'}})

    # Create bezier points
    spline.bezier_points.add(len(points) - 1)
    for i, pt in enumerate(points):
        bp = spline.bezier_points[i]
        bp.co = Vector(pt['co'])
        bp.handle_left_type = pt['type']
        bp.handle_right_type = pt['type']

    obj = bpy.data.objects.new(name, curve_data)
    bpy.context.scene.collection.objects.link(obj)
    return obj

# Separate notes into treble (higher Y) and bass (lower Y) groups
all_positions = sorted(positions, key=lambda p: p['x'])

# Split into treble/bass by Y threshold (based on Project A: ~1.05 midpoint)
y_values = [p['y'] for p in all_positions]
y_mid = (min(y_values) + max(y_values)) / 2

treble_hits = [p for p in all_positions if p['y'] >= y_mid]
bass_hits = [p for p in all_positions if p['y'] < y_mid]

# Sort each group by X
treble_hits.sort(key=lambda p: p['x'])
bass_hits.sort(key=lambda p: p['x'])

# Create bounce curves
head_curve = create_bounce_curve("SimpleBounceCurveObject.005", treble_hits, bounce_height=0.5)
bottom_curve = create_bounce_curve("SimpleBounceCurveObject.006", bass_hits, bounce_height=0.5)

# Apply CURVE modifiers to Projectiles
ph = bpy.data.objects.get("ProjectileHead")
pb = bpy.data.objects.get("ProjectileBottom")

if ph and head_curve:
    mod = ph.modifiers.new("Curve", 'CURVE')
    mod.object = head_curve

if pb and bottom_curve:
    mod = pb.modifiers.new("Curve", 'CURVE')
    mod.object = bottom_curve

print(f"Bounce curves: Head={{len(treble_hits)}} hits, Bottom={{len(bass_hits)}} hits")
print(f"Treble X range: {{treble_hits[0]['x']:.2f}} - {{treble_hits[-1]['x']:.2f}}")
print(f"Bass X range: {{bass_hits[0]['x']:.2f}} - {{bass_hits[-1]['x']:.2f}}")
'''


def script_animate_projectiles(note_timing: list, fps: int = 60) -> str:
    """Set keyframes on ProjectileHead and ProjectileBottom to follow bounce curves.

    Args:
        note_timing: list of {'x': float, 'frame': int, 'group': 'treble'|'bass'}
    """
    timing_json = json.dumps(note_timing)
    return f'''
import bpy
import json

timing = json.loads('{timing_json}')
fps = {fps}

treble_timing = sorted([t for t in timing if t['group'] == 'treble'], key=lambda t: t['frame'])
bass_timing = sorted([t for t in timing if t['group'] == 'bass'], key=lambda t: t['frame'])

def set_projectile_keyframes(obj, curve_obj, hit_timing):
    """Animate the projectile along its bounce curve.

    The CURVE modifier makes the object follow the curve path.
    We keyframe the object's X location to control its position along the curve.
    The curve's shape handles the Z (bounce height).
    """
    if not obj or not hit_timing:
        return

    obj.animation_data_create()
    action = bpy.data.actions.new(f"{{obj.name}}Action")
    obj.animation_data.action = action

    # Keyframe X location to traverse the curve at the right timing
    for t in hit_timing:
        frame = t['frame']
        x_val = t['x']
        y_val = t.get('y', 0)

        obj.location.x = x_val
        obj.location.y = y_val
        obj.location.z = 0
        obj.keyframe_insert(data_path="location", frame=frame)

    # Smooth interpolation
    for fc in action.fcurves:
        for kf in fc.keyframe_points:
            kf.interpolation = 'BEZIER'
            kf.easing = 'AUTO'

ph = bpy.data.objects.get("ProjectileHead")
pb = bpy.data.objects.get("ProjectileBottom")
head_curve = bpy.data.objects.get("SimpleBounceCurveObject.005")
bottom_curve = bpy.data.objects.get("SimpleBounceCurveObject.006")

set_projectile_keyframes(ph, head_curve, treble_timing)
set_projectile_keyframes(pb, bottom_curve, bass_timing)

print(f"Animated: Head={{len(treble_timing)}} kf, Bottom={{len(bass_timing)}} kf")
'''


def script_animate_camera(camera_keyframes: list) -> str:
    """Set CameraController keyframes to follow the score."""
    kf_json = json.dumps(camera_keyframes)
    return f'''
import bpy
import json

keyframes = json.loads('{kf_json}')

cc = bpy.data.objects.get("CameraController")
if cc:
    cc.animation_data_create()
    action = bpy.data.actions.new("CameraControllerAction")
    cc.animation_data.action = action

    for kf in keyframes:
        frame = kf['frame']
        cc.location.x = kf['x']
        cc.location.y = kf.get('y', 0)
        cc.location.z = kf.get('z', 0.641)
        cc.keyframe_insert(data_path="location", frame=frame)

    for fc in action.fcurves:
        for kf in fc.keyframe_points:
            kf.interpolation = 'BEZIER'

# Also animate Camera local transform for intro
cam = bpy.data.objects.get("Camera")
if cam:
    cam.animation_data_create()
    cam_action = bpy.data.actions.new("CameraAction")
    cam.animation_data.action = cam_action

    import math
    cam_kf = [
        (1,   (0.935, -2.333, 1.504), (1.24, -0.129, -0.281)),
        (123, (1.63, -0.805, 0.914),  (1.164, 0.092, -0.413)),
        (297, (0.713, -0.352, 1.233), (1.169, -0.114, -0.884)),
        (403, (-0.058, -0.182, 1.087), (1.299, -0.143, -1.117)),
    ]
    for frame, loc, rot in cam_kf:
        cam.location = loc
        cam.rotation_euler = rot
        cam.keyframe_insert(data_path="location", frame=frame)
        cam.keyframe_insert(data_path="rotation_euler", frame=frame)

    for fc in cam_action.fcurves:
        for kf in fc.keyframe_points:
            kf.interpolation = 'BEZIER'

print(f"Camera animated: CameraController={{len(keyframes)}} kf, Camera intro=4 kf")
'''


def script_import_audio(wav_path: str) -> str:
    """Import audio file into the Sequencer and configure sync."""
    audio_name = Path(wav_path).name
    return f'''
import bpy

scene = bpy.context.scene

if not scene.sequence_editor:
    scene.sequence_editor_create()

# Add sound strip
seq = scene.sequence_editor.sequences.new_sound(
    name=r"{audio_name}",
    filepath=r"{wav_path}",
    channel=1,
    frame_start=-83
)

scene.sync_mode = 'AUDIO_SYNC'
print(f"Audio imported: {{seq.name}}, frames {{seq.frame_final_start}} to {{seq.frame_final_end}}")
'''


def script_setup_review_layout() -> str:
    """Ensure Project B has a visible Sequencer panel for waveform-based review."""
    return '''
import bpy

window = bpy.context.window or (bpy.context.window_manager.windows[0] if bpy.context.window_manager.windows else None)
screen = window.screen if window else None
scene = bpy.context.scene

if not screen:
    print("No active screen; review layout skipped")
else:
    seq_area = next((area for area in screen.areas if area.type == 'SEQUENCE_EDITOR'), None)
    if not seq_area:
        candidates = [area for area in screen.areas if area.type in {'VIEW_3D', 'DOPESHEET_EDITOR'}]
        target = max(candidates, key=lambda area: area.width * area.height) if candidates else None
        if target:
            before = set(screen.areas[:])
            with bpy.context.temp_override(window=window, screen=screen, area=target):
                bpy.ops.screen.area_split(direction='HORIZONTAL', factor=0.35)
            new_areas = [area for area in screen.areas if area not in before]
            seq_area = min(new_areas, key=lambda area: area.height) if new_areas else None
            if not seq_area:
                seq_area = min(screen.areas, key=lambda area: area.height)
            seq_area.type = 'SEQUENCE_EDITOR'

    if seq_area:
        space = seq_area.spaces.active
        if hasattr(space, 'view_type'):
            space.view_type = 'SEQUENCER'
        if hasattr(space, 'display_mode'):
            try:
                space.display_mode = 'WAVEFORM'
            except Exception:
                pass

        if scene.sequence_editor:
            sequences = getattr(scene.sequence_editor, 'sequences_all', scene.sequence_editor.sequences)
            for seq in sequences:
                if getattr(seq, 'type', '') == 'SOUND' and hasattr(seq, 'show_waveform'):
                    seq.show_waveform = True
        print("Review layout ready: SEQUENCE_EDITOR visible")
    else:
        print("Failed to create SEQUENCE_EDITOR area")
'''


def script_setup_compositor_bloom() -> str:
    """Set up Compositor bloom (Glare node) for emission glow effect."""
    return '''
import bpy

scene = bpy.context.scene
scene.use_nodes = True
nodes = scene.node_tree.nodes
links = scene.node_tree.links

for node in nodes:
    nodes.remove(node)

rl = nodes.new("CompositorNodeRLayers")
glare = nodes.new("CompositorNodeGlare")
glare.glare_type = 'BLOOM'
glare.threshold = 0.3
glare.size = 8
glare.quality = 'HIGH'

composite = nodes.new("CompositorNodeComposite")
viewer = nodes.new("CompositorNodeViewer")

links.new(rl.outputs["Image"], glare.inputs["Image"])
links.new(glare.outputs["Image"], composite.inputs["Image"])
links.new(glare.outputs["Image"], viewer.inputs["Image"])

print("Compositor bloom configured (threshold=0.3, size=8)")
'''


def script_setup_world() -> str:
    """Set up dark world background."""
    return '''
import bpy

world = bpy.data.worlds.get("World")
if not world:
    world = bpy.data.worlds.new("World")
bpy.context.scene.world = world
world.use_nodes = True
bg = world.node_tree.nodes.get("Background")
if bg:
    bg.inputs["Color"].default_value = (0.01, 0.01, 0.02, 1.0)
    bg.inputs["Strength"].default_value = 1.0
print("World background set to dark")
'''


def script_fix_curve_settings() -> str:
    """Match curve display settings to Project A (2D fill, thin extrude)."""
    return '''
import bpy

for coll_name in ["NoteHeads", "NoteSymbles"]:
    coll = bpy.data.collections.get(coll_name)
    if coll:
        for obj in coll.objects:
            if obj.type == 'CURVE':
                obj.data.dimensions = '2D'
                obj.data.fill_mode = 'BOTH'
                obj.data.extrude = 0.0002
                obj.data.bevel_depth = 0.0
                obj.data.resolution_u = 12

nl_coll = bpy.data.collections.get("NoteLines")
if nl_coll:
    for obj in nl_coll.objects:
        if obj.type == 'CURVE':
            obj.data.dimensions = '3D'
            obj.data.fill_mode = 'FULL'
            obj.data.bevel_depth = 0.0001
            obj.data.extrude = 0.0
            obj.data.resolution_u = 12

print("Curve settings matched to Project A")
'''


def script_get_notehead_positions() -> str:
    """Extract note head positions from imported SVGs in Blender B."""
    return '''
import bpy
import json
from mathutils import Vector

nh_coll = bpy.data.collections.get("NoteHeads")
if not nh_coll:
    print(json.dumps({"error": "NoteHeads collection not found"}))
else:
    noteheads = []
    for obj in nh_coll.objects:
        if obj.type != 'CURVE':
            continue
        bb = [obj.matrix_world @ Vector(corner) for corner in obj.bound_box]
        center = sum(bb, Vector()) / 8
        noteheads.append({
            'name': obj.name,
            'x': round(center.x, 4),
            'y': round(center.y, 4),
            'z': round(center.z, 4),
        })
    noteheads.sort(key=lambda n: n['x'])
    print(json.dumps({"noteheads": noteheads, "count": len(noteheads)}))
'''
