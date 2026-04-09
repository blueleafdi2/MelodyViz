"""Blender Scene Builder for MelodyViz — V2.

Coordinate system:
  X = time (left → right)
  Z = pitch (down → up, staff is vertical)
  Y = depth (camera at -Y, looking toward +Y)

Grand Staff layout:
  Treble staff Z = TREBLE_Z_OFFSET .. TREBLE_Z_OFFSET + 4
  Bass staff   Z = BASS_Z_OFFSET   .. BASS_Z_OFFSET + 4
  Gap between staffs for visual clarity.

Run via Blender MCP execute_blender_code or:
  blender --background --python scene_builder.py -- /path/to/animation_data.json
"""

from __future__ import annotations

import json
import math
import os
import sys
from pathlib import Path

import bpy

# ---------------------------------------------------------------------------
# Layout constants
# ---------------------------------------------------------------------------

TREBLE_Z_OFFSET = 6.0
BASS_Z_OFFSET = 0.0
TREBLE_Y = 0.0
BASS_Y = 1.5

STAFF_LINE_COUNT = 5
STAFF_LINE_GAP = 1.0
STAFF_LINE_RADIUS = 0.02
BALL_BASE_RADIUS = 0.35

COLORS = {
    "treble": (0.85, 0.35, 1.0),
    "bass":   (1.0, 0.60, 0.08),
}

# ---------------------------------------------------------------------------
# Utility
# ---------------------------------------------------------------------------

def clear_scene():
    bpy.ops.object.select_all(action='SELECT')
    bpy.ops.object.delete()
    for c in list(bpy.data.collections):
        bpy.data.collections.remove(c)
    for m in list(bpy.data.materials):
        bpy.data.materials.remove(m)
    for w in list(bpy.data.worlds):
        bpy.data.worlds.remove(w)
    scene = bpy.context.scene
    if scene.sequence_editor:
        for seq in list(scene.sequence_editor.sequences):
            scene.sequence_editor.sequences.remove(seq)


def get_col(name: str) -> bpy.types.Collection:
    if name in bpy.data.collections:
        return bpy.data.collections[name]
    col = bpy.data.collections.new(name)
    bpy.context.scene.collection.children.link(col)
    return col


def link(obj, col):
    col.objects.link(obj)
    if obj.name in bpy.context.scene.collection.objects:
        bpy.context.scene.collection.objects.unlink(obj)


# ---------------------------------------------------------------------------
# Materials
# ---------------------------------------------------------------------------

def make_ball_material(name: str, color: tuple, emission: float = 20.0):
    mat = bpy.data.materials.new(name)
    mat.use_nodes = True
    nodes = mat.node_tree.nodes
    links = mat.node_tree.links
    nodes.clear()

    out = nodes.new("ShaderNodeOutputMaterial")
    out.location = (600, 0)

    em = nodes.new("ShaderNodeEmission")
    em.inputs["Color"].default_value = (*color, 1.0)
    em.inputs["Strength"].default_value = emission
    em.location = (0, 200)

    glass = nodes.new("ShaderNodeBsdfGlass")
    glass.inputs["Color"].default_value = (*color, 1.0)
    glass.inputs["Roughness"].default_value = 0.05
    glass.inputs["IOR"].default_value = 1.45
    glass.location = (0, -100)

    add_sh = nodes.new("ShaderNodeAddShader")
    add_sh.location = (300, 0)

    links.new(em.outputs[0], add_sh.inputs[0])
    links.new(glass.outputs[0], add_sh.inputs[1])
    links.new(add_sh.outputs[0], out.inputs[0])
    return mat


def make_staff_material():
    mat = bpy.data.materials.new("StaffLine_Mat")
    mat.use_nodes = True
    bsdf = mat.node_tree.nodes.get("Principled BSDF")
    if bsdf:
        bsdf.inputs["Base Color"].default_value = (0.35, 0.35, 0.45, 1.0)
        bsdf.inputs["Metallic"].default_value = 0.6
        bsdf.inputs["Roughness"].default_value = 0.3
        bsdf.inputs["Emission Color"].default_value = (0.12, 0.12, 0.20, 1.0)
        bsdf.inputs["Emission Strength"].default_value = 0.5
    return mat


def make_note_material():
    mat = bpy.data.materials.new("NoteHead_Mat")
    mat.use_nodes = True
    bsdf = mat.node_tree.nodes.get("Principled BSDF")
    if bsdf:
        bsdf.inputs["Base Color"].default_value = (0.18, 0.18, 0.28, 1.0)
        bsdf.inputs["Metallic"].default_value = 0.5
        bsdf.inputs["Roughness"].default_value = 0.35
        bsdf.inputs["Emission Color"].default_value = (0.4, 0.4, 0.6, 1.0)
        bsdf.inputs["Emission Strength"].default_value = 1.0
    return mat


def make_stem_material():
    mat = bpy.data.materials.new("Stem_Mat")
    mat.use_nodes = True
    bsdf = mat.node_tree.nodes.get("Principled BSDF")
    if bsdf:
        bsdf.inputs["Base Color"].default_value = (0.08, 0.08, 0.12, 1.0)
        bsdf.inputs["Metallic"].default_value = 0.4
        bsdf.inputs["Roughness"].default_value = 0.5
        bsdf.inputs["Emission Color"].default_value = (0.20, 0.20, 0.35, 1.0)
        bsdf.inputs["Emission Strength"].default_value = 0.3
    return mat


# ---------------------------------------------------------------------------
# World & Rendering
# ---------------------------------------------------------------------------

def build_world(scene):
    world = bpy.data.worlds.new("MelodyVizWorld")
    scene.world = world
    world.use_nodes = True
    nodes = world.node_tree.nodes
    links = world.node_tree.links
    nodes.clear()

    out = nodes.new("ShaderNodeOutputWorld")
    out.location = (300, 0)
    bg = nodes.new("ShaderNodeBackground")
    bg.inputs["Color"].default_value = (0.015, 0.015, 0.04, 1.0)
    bg.inputs["Strength"].default_value = 0.1
    bg.location = (100, 0)
    links.new(bg.outputs[0], out.inputs[0])

    scene.render.engine = "BLENDER_EEVEE_NEXT"


def build_compositor_bloom(scene):
    """Set up Glare node for bloom (required for EEVEE_NEXT in Blender 4.x)."""
    scene.use_nodes = True
    tree = scene.node_tree
    nodes = tree.nodes
    links = tree.links
    nodes.clear()

    rl = nodes.new("CompositorNodeRLayers")
    rl.location = (0, 0)

    glare = nodes.new("CompositorNodeGlare")
    glare.glare_type = "BLOOM"
    glare.threshold = 0.3
    glare.quality = "HIGH"
    glare.size = 8
    glare.location = (300, 0)

    comp = nodes.new("CompositorNodeComposite")
    comp.location = (600, 0)

    links.new(rl.outputs["Image"], glare.inputs["Image"])
    links.new(glare.outputs["Image"], comp.inputs["Image"])


# ---------------------------------------------------------------------------
# Staff construction
# ---------------------------------------------------------------------------

def build_staff(col, data: dict):
    staff_mat = make_staff_material()
    length = data["staff_length"]

    for label, sy, z_off in [("Treble", TREBLE_Y, TREBLE_Z_OFFSET),
                              ("Bass", BASS_Y, BASS_Z_OFFSET)]:
        for i in range(STAFF_LINE_COUNT):
            z = z_off + i * STAFF_LINE_GAP
            bpy.ops.mesh.primitive_cylinder_add(
                radius=STAFF_LINE_RADIUS, depth=length,
                location=(length / 2, sy, z),
                rotation=(0, math.pi / 2, 0),
            )
            line = bpy.context.active_object
            line.name = f"Staff_{label}_{i}"
            line.data.materials.append(staff_mat)
            link(line, col)

    # Bar lines
    bar_mat = make_staff_material()
    bpm = data["bpm"]
    ts = data["time_signature"]
    bar_interval = (60.0 / bpm) * ts[0]
    staff_h = (STAFF_LINE_COUNT - 1) * STAFF_LINE_GAP
    x_speed = data["x_speed"]

    t = 0.0
    idx = 0
    while t <= data["duration"]:
        x = t * x_speed
        for lb, sy, z_off in [("T", TREBLE_Y, TREBLE_Z_OFFSET),
                               ("B", BASS_Y, BASS_Z_OFFSET)]:
            bpy.ops.mesh.primitive_cylinder_add(
                radius=0.012, depth=staff_h,
                location=(x, sy, z_off + staff_h / 2),
            )
            bar = bpy.context.active_object
            bar.name = f"Bar_{lb}_{idx}"
            bar.data.materials.append(bar_mat)
            link(bar, col)
        t += bar_interval
        idx += 1


# ---------------------------------------------------------------------------
# Notes (fast instancing)
# ---------------------------------------------------------------------------

def build_notes(col, data: dict):
    note_mat = make_note_material()
    stem_mat = make_stem_material()
    bpm = data["bpm"]
    beat_dur = 60.0 / bpm

    bpy.ops.mesh.primitive_uv_sphere_add(
        radius=0.28, segments=10, ring_count=6, location=(0, 0, -1000))
    ref_head = bpy.context.active_object
    ref_head.scale = (1.0, 0.5, 0.65)
    bpy.ops.object.transform_apply(scale=True)
    ref_head_data = ref_head.data
    bpy.data.objects.remove(ref_head)

    bpy.ops.mesh.primitive_cylinder_add(
        radius=0.02, depth=2.8, location=(0, 0, -1000))
    ref_stem = bpy.context.active_object
    ref_stem_data = ref_stem.data
    bpy.data.objects.remove(ref_stem)

    for idx, m in enumerate(data["note_markers"]):
        staff = m["staff"]
        z_off = TREBLE_Z_OFFSET if staff == "treble" else BASS_Z_OFFSET
        sy = TREBLE_Y if staff == "treble" else BASS_Y
        x, z = m["x"], m["z"] + z_off

        head = bpy.data.objects.new(f"NH_{idx}", ref_head_data)
        head.location = (x, sy, z)
        head.rotation_euler = (0, 0, math.radians(-12))
        head.data.materials.clear()
        head.data.materials.append(note_mat)
        link(head, col)

        beats = m["duration_sec"] / beat_dur
        if beats < 3.5:
            staff_mid_z = z_off + 2.0
            stem_up = z >= staff_mid_z
            d = -1 if stem_up else 1
            sx = x + (0.22 if not stem_up else -0.22)
            sz = z + d * 1.4

            stem = bpy.data.objects.new(f"ST_{idx}", ref_stem_data)
            stem.location = (sx, sy, sz)
            stem.data.materials.clear()
            stem.data.materials.append(stem_mat)
            link(stem, col)


# ---------------------------------------------------------------------------
# Balls with keyframe animation
# ---------------------------------------------------------------------------

def build_balls(col, data: dict):
    total_kf = 0

    for track in data["ball_tracks"]:
        staff = track["staff"]
        z_off = TREBLE_Z_OFFSET if staff == "treble" else BASS_Z_OFFSET
        y_pos = TREBLE_Y if staff == "treble" else BASS_Y

        color = COLORS.get(track["color"], COLORS["treble"])
        mat = make_ball_material(f"BallMat_{track['ball_id']}", color, 20.0)

        bpy.ops.mesh.primitive_uv_sphere_add(
            radius=BALL_BASE_RADIUS, segments=32, ring_count=24,
            location=(0, y_pos, -100),
        )
        ball = bpy.context.active_object
        ball.name = f"Ball_{track['ball_id']}"
        ball.data.materials.append(mat)
        bpy.ops.object.shade_smooth()
        link(ball, col)

        em_node = None
        for node in mat.node_tree.nodes:
            if node.type == "EMISSION":
                em_node = node
                break

        kfs = sorted(track["keyframes"], key=lambda k: k["frame"])
        for kf in kfs:
            f = kf["frame"]
            ball.location = (kf["x"], y_pos, kf["z"] + z_off)
            ball.keyframe_insert(data_path="location", frame=f)
            sc = kf["scale"]
            ball.scale = (sc, sc, sc)
            ball.keyframe_insert(data_path="scale", frame=f)
            if em_node:
                em_node.inputs["Strength"].default_value = kf["emission"] * 2.5
                em_node.inputs["Strength"].keyframe_insert(
                    data_path="default_value", frame=f)

        if ball.animation_data and ball.animation_data.action:
            for fc in ball.animation_data.action.fcurves:
                for kp in fc.keyframe_points:
                    kp.interpolation = "BEZIER"
                    kp.easing = "AUTO"

        total_kf += len(kfs)

    return total_kf


# ---------------------------------------------------------------------------
# Camera follow
# ---------------------------------------------------------------------------

def build_camera(data: dict):
    mid_z = (BASS_Z_OFFSET + TREBLE_Z_OFFSET + (STAFF_LINE_COUNT - 1)) / 2
    mid_y = (TREBLE_Y + BASS_Y) / 2
    fps = data["fps"]
    x_speed = data["x_speed"]
    total_frames = data["total_frames"]

    cam_data = bpy.data.cameras.new("MelodyCam")
    cam_data.lens = 28
    cam_data.clip_start = 0.1
    cam_data.clip_end = 2000.0
    cam = bpy.data.objects.new("MelodyCam", cam_data)
    bpy.context.scene.collection.objects.link(cam)
    bpy.context.scene.camera = cam

    cam_dist = 14.0
    cam_z = mid_z + 0.5
    look_ahead = 4.0

    target = bpy.data.objects.new("CamTarget", None)
    bpy.context.scene.collection.objects.link(target)

    tc = cam.constraints.new(type="TRACK_TO")
    tc.target = target
    tc.track_axis = "TRACK_NEGATIVE_Z"
    tc.up_axis = "UP_Y"

    kf_step = max(1, fps // 4)
    for frame in range(0, total_frames + 1, kf_step):
        t = frame / fps
        cx = t * x_speed + look_ahead
        cam.location = (cx, -cam_dist, cam_z)
        cam.keyframe_insert(data_path="location", frame=frame)
        target.location = (cx, mid_y, mid_z)
        target.keyframe_insert(data_path="location", frame=frame)

    for obj in [cam, target]:
        if obj.animation_data and obj.animation_data.action:
            for fc in obj.animation_data.action.fcurves:
                for kp in fc.keyframe_points:
                    kp.interpolation = "BEZIER"
                    kp.easing = "AUTO"


# ---------------------------------------------------------------------------
# Lighting
# ---------------------------------------------------------------------------

def build_lighting():
    key = bpy.data.lights.new("KeyLight", type="SUN")
    key.energy = 1.2
    key.color = (0.85, 0.90, 1.0)
    key_obj = bpy.data.objects.new("KeyLight", key)
    key_obj.location = (0, -15, 20)
    key_obj.rotation_euler = (math.radians(60), 0, math.radians(10))
    bpy.context.scene.collection.objects.link(key_obj)

    rim = bpy.data.lights.new("RimLight", type="SUN")
    rim.energy = 0.4
    rim.color = (1.0, 0.85, 0.7)
    rim_obj = bpy.data.objects.new("RimLight", rim)
    rim_obj.location = (0, 10, 15)
    rim_obj.rotation_euler = (math.radians(-45), 0, 0)
    bpy.context.scene.collection.objects.link(rim_obj)


# ---------------------------------------------------------------------------
# Audio import
# ---------------------------------------------------------------------------

def import_audio(data: dict):
    audio_path = data.get("audio_path", "")
    if not audio_path or not os.path.isfile(audio_path):
        print(f"[MelodyViz] No audio at: {audio_path}")
        return

    scene = bpy.context.scene
    if not scene.sequence_editor:
        scene.sequence_editor_create()

    scene.sequence_editor.sequences.new_sound(
        name="MelodyViz_Audio", filepath=audio_path,
        channel=1, frame_start=0,
    )
    scene.sync_mode = "AUDIO_SYNC"
    print(f"[MelodyViz] Audio imported: {audio_path}")


# ---------------------------------------------------------------------------
# Main entry
# ---------------------------------------------------------------------------

def build_scene(json_path: str) -> str:
    with open(json_path) as f:
        data = json.load(f)

    scene = bpy.context.scene
    scene.frame_start = 0
    scene.frame_end = data["total_frames"]
    scene.render.fps = data["fps"]
    scene.render.resolution_x = 1920
    scene.render.resolution_y = 1080

    clear_scene()
    build_world(scene)
    build_compositor_bloom(scene)
    build_lighting()

    staff_col = get_col("Staff")
    build_staff(staff_col, data)

    notes_col = get_col("Notes")
    build_notes(notes_col, data)

    balls_col = get_col("Balls")
    n_kf = build_balls(balls_col, data)

    build_camera(data)
    import_audio(data)

    # Disable viewport overlays
    for area in bpy.context.screen.areas:
        if area.type == "VIEW_3D":
            for space in area.spaces:
                if space.type == "VIEW_3D":
                    space.overlay.show_overlays = False
                    space.shading.type = "RENDERED"
                    break

    scene.frame_set(1)
    bpy.context.view_layer.update()

    n_notes = len(data["note_markers"])
    n_tracks = len(data["ball_tracks"])
    return (
        f"MelodyViz scene built!\n"
        f"  Duration: {data['duration']:.1f}s @ {data['fps']}fps = {data['total_frames']} frames\n"
        f"  BPM: {data['bpm']}, Time sig: {data['time_signature']}\n"
        f"  Notes: {n_notes}, Ball tracks: {n_tracks}, Keyframes: {n_kf}\n"
        f"  Staff: treble Z={TREBLE_Z_OFFSET}-{TREBLE_Z_OFFSET+4}, "
        f"bass Z={BASS_Z_OFFSET}-{BASS_Z_OFFSET+4}\n"
        f"  Audio: {data.get('audio_path', 'none')}\n"
        f"  Bloom: Compositor Glare node"
    )


if __name__ == "__main__":
    argv = sys.argv
    if "--" in argv:
        json_path = argv[argv.index("--") + 1]
    else:
        json_path = os.environ.get("MELODYVIZ_JSON", "")

    if not json_path:
        print("Usage: Set MELODYVIZ_JSON env var or pass path after '--'")
        sys.exit(1)

    result = build_scene(json_path)
    print(result)
