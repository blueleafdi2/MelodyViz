"""Blender Scene Builder for MelodyViz.

This script runs INSIDE Blender (via bpy). It reads a JSON file produced by
the MelodyViz preprocessor and builds the complete 3D animation scene.

Usage via Blender MCP:
    Set MELODYVIZ_JSON to the path of your animation_data.json, then execute
    this script via execute_blender_code.

Usage as standalone Blender script:
    blender --background --python scene_builder.py -- /path/to/animation_data.json
"""

from __future__ import annotations

import json
import math
import os
import sys
from pathlib import Path

import bpy
import mathutils

# ---------------------------------------------------------------------------
# Configuration
# ---------------------------------------------------------------------------

COLORS = {
    "treble": (0.85, 0.44, 1.0),    # #D970FF pink-purple
    "bass":   (1.0, 0.67, 0.13),     # #FFAA22 orange-gold
}
BG_COLOR = (0.04, 0.04, 0.10)         # deep navy
STAFF_COLOR = (0.4, 0.4, 0.5, 1.0)
NOTE_COLOR = (0.13, 0.13, 0.20, 1.0)
STAFF_LINE_COUNT = 5
STAFF_LINE_GAP = 1.0


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def clear_scene():
    """Remove all objects, keeping the camera and light."""
    bpy.ops.object.select_all(action='SELECT')
    bpy.ops.object.delete()
    for c in bpy.data.collections:
        bpy.data.collections.remove(c)


def get_or_create_collection(name: str) -> bpy.types.Collection:
    if name in bpy.data.collections:
        return bpy.data.collections[name]
    col = bpy.data.collections.new(name)
    bpy.context.scene.collection.children.link(col)
    return col


def create_emissive_material(name: str, color: tuple, emission: float = 5.0):
    mat = bpy.data.materials.new(name)
    mat.use_nodes = True
    nodes = mat.node_tree.nodes
    links = mat.node_tree.links
    nodes.clear()

    output = nodes.new("ShaderNodeOutputMaterial")
    output.location = (400, 0)

    emission_node = nodes.new("ShaderNodeEmission")
    emission_node.inputs["Color"].default_value = (*color, 1.0)
    emission_node.inputs["Strength"].default_value = emission
    emission_node.location = (0, 100)

    glossy = nodes.new("ShaderNodeBsdfGlossy")
    glossy.inputs["Color"].default_value = (*color, 1.0)
    glossy.inputs["Roughness"].default_value = 0.2
    glossy.location = (0, -100)

    mix = nodes.new("ShaderNodeMixShader")
    mix.inputs["Fac"].default_value = 0.7
    mix.location = (200, 0)

    links.new(emission_node.outputs[0], mix.inputs[1])
    links.new(glossy.outputs[0], mix.inputs[2])
    links.new(mix.outputs[0], output.inputs[0])
    return mat


def create_staff_material():
    mat = bpy.data.materials.new("StaffLine")
    mat.use_nodes = True
    bsdf = mat.node_tree.nodes.get("Principled BSDF")
    if bsdf:
        bsdf.inputs["Base Color"].default_value = STAFF_COLOR
        bsdf.inputs["Metallic"].default_value = 0.3
        bsdf.inputs["Roughness"].default_value = 0.8
    return mat


def create_note_material():
    mat = bpy.data.materials.new("NoteHead")
    mat.use_nodes = True
    bsdf = mat.node_tree.nodes.get("Principled BSDF")
    if bsdf:
        bsdf.inputs["Base Color"].default_value = NOTE_COLOR
        bsdf.inputs["Metallic"].default_value = 0.5
        bsdf.inputs["Roughness"].default_value = 0.4
    return mat


# ---------------------------------------------------------------------------
# Scene construction
# ---------------------------------------------------------------------------

def build_world(scene):
    """Set up world background and bloom."""
    world = bpy.data.worlds.new("MelodyVizWorld")
    scene.world = world
    world.use_nodes = True
    bg = world.node_tree.nodes.get("Background")
    if bg:
        bg.inputs["Color"].default_value = (*BG_COLOR, 1.0)
        bg.inputs["Strength"].default_value = 0.3

    scene.render.engine = 'BLENDER_EEVEE_NEXT'
    scene.eevee.use_bloom = True
    scene.eevee.bloom_threshold = 0.8
    scene.eevee.bloom_intensity = 0.5
    scene.eevee.bloom_radius = 6.0


def build_staff_lines(col, staff_y: float, length: float, label: str):
    """Create 5 staff lines for one staff."""
    staff_mat = create_staff_material()
    for i in range(STAFF_LINE_COUNT):
        z = i * STAFF_LINE_GAP
        bpy.ops.mesh.primitive_cylinder_add(
            radius=0.03, depth=length,
            location=(length / 2, staff_y, z),
            rotation=(0, math.pi / 2, 0),
        )
        line = bpy.context.active_object
        line.name = f"Staff_{label}_{i}"
        line.data.materials.append(staff_mat)
        col.objects.link(line)
        bpy.context.scene.collection.objects.unlink(line)


def build_bar_lines(col, treble_y, bass_y, length, bpm, duration):
    """Add vertical bar lines at regular intervals."""
    bar_mat = create_staff_material()
    beat_duration = 60.0 / bpm
    bar_interval = beat_duration * 4  # assuming 4/4
    t = 0.0
    while t <= duration:
        x = t * 4.0  # default x_speed
        for staff_y in [treble_y, bass_y]:
            bpy.ops.mesh.primitive_cylinder_add(
                radius=0.02,
                depth=STAFF_LINE_GAP * (STAFF_LINE_COUNT - 1),
                location=(x, staff_y, (STAFF_LINE_COUNT - 1) * STAFF_LINE_GAP / 2),
                rotation=(0, 0, 0),
            )
            bar = bpy.context.active_object
            bar.name = f"Bar_{staff_y:.0f}_{t:.1f}"
            bar.data.materials.append(bar_mat)
            bar.scale[2] = 1.0
            col.objects.link(bar)
            bpy.context.scene.collection.objects.unlink(bar)
        t += bar_interval


def build_note_markers(col, markers: list, data: dict):
    """Place note head meshes on the staff."""
    note_mat = create_note_material()
    treble_y = data["treble_y"]
    bass_y = data["bass_y"]

    for idx, m in enumerate(markers):
        staff_y = treble_y if m["staff"] == "treble" else bass_y
        bpy.ops.mesh.primitive_uv_sphere_add(
            radius=0.25, segments=12, ring_count=8,
            location=(m["x"], staff_y, m["z"]),
        )
        note = bpy.context.active_object
        note.name = f"Note_{idx}"
        note.scale = (1.0, 0.7, 0.7)
        note.data.materials.append(note_mat)
        col.objects.link(note)
        bpy.context.scene.collection.objects.unlink(note)

        if len(markers) > 200 and idx % 4 != 0:
            note.hide_viewport = True
            note.hide_render = True


def build_balls(col, ball_tracks: list, data: dict):
    """Create ball objects and animate them with keyframes."""
    for track in ball_tracks:
        color_key = track["color"]
        color = COLORS.get(color_key, COLORS["treble"])
        mat = create_emissive_material(
            f"Ball_{track['ball_id']}", color, emission=5.0
        )

        bpy.ops.mesh.primitive_uv_sphere_add(
            radius=0.35, segments=24, ring_count=16,
            location=(0, 0, 0),
        )
        ball = bpy.context.active_object
        ball.name = f"Ball_{track['ball_id']}"
        ball.data.materials.append(mat)

        bpy.ops.object.shade_smooth()

        col.objects.link(ball)
        bpy.context.scene.collection.objects.unlink(ball)

        emission_node = mat.node_tree.nodes.get("Emission")

        keyframes = sorted(track["keyframes"], key=lambda k: k["frame"])
        for kf in keyframes:
            frame = kf["frame"]
            ball.location = (kf["x"], kf["y"], kf["z"])
            ball.keyframe_insert(data_path="location", frame=frame)

            sc = kf["scale"]
            ball.scale = (sc, sc, sc)
            ball.keyframe_insert(data_path="scale", frame=frame)

            if emission_node:
                emission_node.inputs["Strength"].default_value = kf["emission"]
                emission_node.inputs["Strength"].keyframe_insert(
                    data_path="default_value", frame=frame
                )

        if ball.animation_data and ball.animation_data.action:
            for fc in ball.animation_data.action.fcurves:
                for kp in fc.keyframe_points:
                    kp.interpolation = 'BEZIER'
                    kp.easing = 'AUTO'


def build_camera(data: dict):
    """Position camera to frame the full staff."""
    mid_x = data["staff_length"] / 2
    mid_y = (data["treble_y"] + data["bass_y"]) / 2
    mid_z = 2.0

    cam_data = bpy.data.cameras.new("MelodyCam")
    cam_data.lens = 35
    cam = bpy.data.objects.new("MelodyCam", cam_data)
    bpy.context.scene.collection.objects.link(cam)
    bpy.context.scene.camera = cam

    cam_distance = max(data["staff_length"] * 0.6, 30)
    cam.location = (mid_x, mid_y - cam_distance, mid_z + 15)

    track = cam.constraints.new(type='TRACK_TO')
    empty = bpy.data.objects.new("CamTarget", None)
    empty.location = (mid_x, mid_y, mid_z)
    bpy.context.scene.collection.objects.link(empty)
    track.target = empty
    track.track_axis = 'TRACK_NEGATIVE_Z'
    track.up_axis = 'UP_Y'


def build_lighting():
    """Add key, fill, and rim lights."""
    light_data = bpy.data.lights.new("KeyLight", type='SUN')
    light_data.energy = 2.0
    light_data.color = (0.9, 0.9, 1.0)
    light_obj = bpy.data.objects.new("KeyLight", light_data)
    light_obj.location = (0, -10, 20)
    light_obj.rotation_euler = (math.radians(45), 0, math.radians(15))
    bpy.context.scene.collection.objects.link(light_obj)


# ---------------------------------------------------------------------------
# Main entry point
# ---------------------------------------------------------------------------

def build_scene(json_path: str) -> str:
    """Build the complete MelodyViz scene from animation data JSON."""
    with open(json_path) as f:
        data = json.load(f)

    scene = bpy.context.scene
    scene.frame_start = 0
    scene.frame_end = data["total_frames"]
    scene.render.fps = data["fps"]

    clear_scene()

    build_world(scene)
    build_lighting()

    staff_col = get_or_create_collection("Staff")
    build_staff_lines(staff_col, data["treble_y"], data["staff_length"], "Treble")
    build_staff_lines(staff_col, data["bass_y"], data["staff_length"], "Bass")
    build_bar_lines(
        staff_col, data["treble_y"], data["bass_y"],
        data["staff_length"], data["bpm"], data["duration"]
    )

    notes_col = get_or_create_collection("Notes")
    build_note_markers(notes_col, data["note_markers"], data)

    balls_col = get_or_create_collection("Balls")
    build_balls(balls_col, data["ball_tracks"], data)

    build_camera(data)

    scene.frame_set(1)
    bpy.context.view_layer.update()

    n_notes = len(data["note_markers"])
    n_tracks = len(data["ball_tracks"])
    n_kf = sum(len(t["keyframes"]) for t in data["ball_tracks"])
    return (
        f"MelodyViz scene built successfully!\\n"
        f"  Duration: {data['duration']:.1f}s @ {data['fps']}fps = {data['total_frames']} frames\\n"
        f"  BPM: {data['bpm']}, Time sig: {data['time_signature']}\\n"
        f"  Notes: {n_notes}, Ball tracks: {n_tracks}, Keyframes: {n_kf}\\n"
        f"  Staff length: {data['staff_length']:.1f} units"
    )


# ---------------------------------------------------------------------------
# Script execution modes
# ---------------------------------------------------------------------------

if __name__ == "__main__":
    # Standalone: blender --python scene_builder.py -- path.json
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
