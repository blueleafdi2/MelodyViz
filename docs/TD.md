# MelodyViz — 技术设计文档 (TD)

## 1. 系统架构总览

```
┌─────────────────────────────────────────────────────────────────┐
│                        MelodyViz Pipeline                       │
├─────────────────────────────────────────────────────────────────┤
│                                                                  │
│  ┌──────────┐    ┌──────────┐    ┌───────────┐    ┌──────────┐ │
│  │  Audio    │    │  Music   │    │  Animation│    │  Blender │ │
│  │  Input    │───▶│  Parser  │───▶│  Planner  │───▶│  Builder │ │
│  │  Module   │    │  Module  │    │  Module   │    │  Module  │ │
│  └──────────┘    └──────────┘    └───────────┘    └──────────┘ │
│       │               │               │                │        │
│   MP3/MIDI/       NoteEvent       BallKeyframe      Blender    │
│   MusicXML         列表             列表           MCP 调用    │
│                                                                  │
└─────────────────────────────────────────────────────────────────┘
```

### 1.1 四个核心模块

| 模块 | 输入 | 输出 | 依赖 |
|------|------|------|------|
| Audio Input | MP3/MIDI/MusicXML 文件 | 标准化音频数据 | basic-pitch, mido |
| Music Parser | 标准化音频数据 | `List[NoteEvent]` | music21, pretty_midi |
| Animation Planner | `List[NoteEvent]` | `List[BallKeyframe]` | 自研算法 |
| Blender Builder | `List[BallKeyframe]` | Blender 3D 场景 | Blender MCP |

---

## 2. 数据结构定义

### 2.1 NoteEvent（音符事件）

```python
@dataclass
class NoteEvent:
    """从 MIDI/MusicXML 解析出的单个音符事件"""
    pitch: int              # MIDI 音高编号 (0-127, 60=C4)
    start_time: float       # 开始时间 (秒)
    end_time: float         # 结束时间 (秒)
    duration: float         # 持续时间 (秒)
    velocity: int           # 力度 (0-127)
    staff: int              # 所属谱表 (0=高音谱, 1=低音谱)
    voice: int              # 声部编号 (同一谱表内)
    measure: int            # 所在小节号
    beat: float             # 小节内的拍位 (1.0=第1拍)
    note_type: str          # 音符类型: 'whole', 'half', 'quarter', 'eighth', '16th'
    is_tied: bool           # 是否有连音线
    is_grace: bool          # 是否是装饰音
    articulation: str       # 演奏法: 'normal', 'staccato', 'legato', 'accent'
```

### 2.2 BeatSlice（节拍切片）

```python
@dataclass
class BeatSlice:
    """某一时刻所有同时发声的音符的集合"""
    time: float                     # 时间点 (秒)
    x_position: float               # 在谱面上的 X 坐标
    treble_notes: List[NoteEvent]   # 高音谱表的音符列表
    bass_notes: List[NoteEvent]     # 低音谱表的音符列表
    tempo: float                    # 当前 BPM
    time_signature: Tuple[int,int]  # 当前拍号 (分子, 分母)
```

### 2.3 BallState（小球状态）

```python
@dataclass
class BallState:
    """某一帧中单个小球的状态"""
    ball_id: str            # 小球唯一 ID (如 "treble_0", "bass_2")
    staff: int              # 所属谱表
    x: float                # X 坐标 (时间方向)
    y: float                # Y 坐标 (谱表方向, 固定)
    z: float                # Z 坐标 (音高/高度方向)
    radius: float           # 球体半径
    mode: str               # 'active' | 'idle' | 'splitting' | 'merging'
    emission: float         # 辉光强度 (0-15)
    target_note: Optional[NoteEvent]  # 目标音符 (idle 时为 None)
    ring_radius: float      # ring 模式时的环半径 (active 时=0)
```

### 2.4 BallKeyframe（小球关键帧）

```python
@dataclass
class BallKeyframe:
    """小球动画的完整关键帧序列"""
    ball_id: str
    staff: int
    color: Tuple[float,float,float]  # RGB 颜色
    keyframes: List[Dict]   # [{'frame': int, 'x': float, 'y': float, 'z': float, 
                            #   'scale': float, 'emission': float, 'mode': str}]
    spawn_frame: int        # 球生成的帧
    despawn_frame: int      # 球消失的帧
    parent_ball_id: Optional[str]   # 分裂来源球 ID
    child_ball_ids: List[str]       # 分裂出的子球 IDs
```

---

## 3. 模块详细设计

### 3.1 Audio Input Module（音频输入模块）

#### 3.1.1 支持的输入格式

| 格式 | 处理方式 | 精度 |
|------|---------|------|
| MIDI (.mid/.midi) | 直接解析 | 100% 精确 |
| MusicXML (.xml/.musicxml) | music21 解析 | 100% 精确，含谱面信息 |
| MP3/WAV/FLAC | basic-pitch AI 转换 → MIDI | ~90% 精度 |

#### 3.1.2 MP3 → MIDI 转换流程

```python
from basic_pitch.inference import predict
from basic_pitch import ICASSP_2022_MODEL_PATH

def mp3_to_midi(audio_path: str, output_midi_path: str):
    """使用 Spotify basic-pitch 将 MP3 转换为 MIDI"""
    model_output, midi_data, note_events = predict(
        audio_path,
        ICASSP_2022_MODEL_PATH,
        onset_threshold=0.5,      # 音符起始检测阈值
        frame_threshold=0.3,       # 帧级别检测阈值
        minimum_note_length=58,    # 最短音符长度 (ms)
        minimum_frequency=65.4,    # 最低频率 (C2)
        maximum_frequency=2093.0,  # 最高频率 (C7)
    )
    midi_data.write(output_midi_path)
    return note_events
```

#### 3.1.3 谱表分配算法

MIDI 数据中，左右手的分配规则：

```python
def assign_staff(note_events: List[NoteEvent], split_pitch: int = 60) -> List[NoteEvent]:
    """
    将音符分配到高音谱或低音谱。
    split_pitch = 60 (Middle C = C4) 是默认分界点。
    
    对于 MIDI 文件：
    - Track 0 / Channel 0 通常是右手 → 高音谱
    - Track 1 / Channel 1 通常是左手 → 低音谱
    
    对于 MP3 转换的 MIDI（无 track 信息）：
    - 使用音高分界：>= split_pitch → 高音谱，< split_pitch → 低音谱
    - 使用聚类算法 (K-means on pitch) 优化分界点
    """
    for note in note_events:
        if note.pitch >= split_pitch:
            note.staff = 0  # treble
        else:
            note.staff = 1  # bass
    return note_events
```

### 3.2 Music Parser Module（音乐解析模块）

#### 3.2.1 MIDI 解析

```python
import pretty_midi

def parse_midi(midi_path: str) -> List[BeatSlice]:
    """解析 MIDI 文件，生成 BeatSlice 序列"""
    midi = pretty_midi.PrettyMIDI(midi_path)
    
    # 提取所有音符事件
    note_events = []
    for instrument in midi.instruments:
        if instrument.is_drum:
            continue
        for note in instrument.notes:
            note_events.append(NoteEvent(
                pitch=note.pitch,
                start_time=note.start,
                end_time=note.end,
                duration=note.end - note.start,
                velocity=note.velocity,
                staff=0,  # 后续由 assign_staff 分配
                voice=0,
                measure=0,  # 后续计算
                beat=0.0,   # 后续计算
                note_type=classify_note_type(note.end - note.start, midi.get_tempo_changes()),
                is_tied=False,
                is_grace=False,
                articulation='normal'
            ))
    
    # 分配谱表
    note_events = assign_staff(note_events)
    
    # 按时间切片
    beat_slices = group_into_slices(note_events, midi.get_tempo_changes())
    
    return beat_slices
```

#### 3.2.2 时间切片算法

```python
def group_into_slices(
    notes: List[NoteEvent], 
    tempo_changes,
    quantize_resolution: float = 0.05  # 50ms 量化精度
) -> List[BeatSlice]:
    """
    将音符按时间分组为切片。
    同时发声（时间差 < quantize_resolution）的音符归为同一切片。
    """
    # 按 start_time 排序
    notes.sort(key=lambda n: n.start_time)
    
    slices = []
    current_slice_notes = [notes[0]]
    current_time = notes[0].start_time
    
    for note in notes[1:]:
        if note.start_time - current_time < quantize_resolution:
            current_slice_notes.append(note)
        else:
            slices.append(create_beat_slice(current_slice_notes, current_time))
            current_slice_notes = [note]
            current_time = note.start_time
    
    # 最后一组
    if current_slice_notes:
        slices.append(create_beat_slice(current_slice_notes, current_time))
    
    return slices
```

#### 3.2.3 音高 → Z 坐标映射

```python
# 五线谱线对应的 MIDI 音高
TREBLE_LINES = {
    'E4': 64, 'G4': 67, 'B4': 71, 'D5': 74, 'F5': 77  # 从下到上
}
BASS_LINES = {
    'G2': 43, 'B2': 47, 'D3': 50, 'F3': 53, 'A3': 57   # 从下到上
}

STAFF_SPACE = 1.0  # 线间距 = 1.0 Blender unit

def pitch_to_z(pitch: int, staff: int) -> float:
    """
    将 MIDI 音高转换为 Z 坐标。
    每个半音 = 0.5 个 staff space。
    
    高音谱表底线 (E4=64) 对应 z = 0
    低音谱表底线 (G2=43) 对应 z = -STAFF_GAP
    """
    if staff == 0:  # treble
        base_pitch = 64  # E4
        base_z = 0.0
    else:  # bass
        base_pitch = 43  # G2
        base_z = -9.0    # 谱表间距(4) + 5线间距(4) + 额外间距(1)
    
    # 每个半音对应 0.5 个 staff space
    z = base_z + (pitch - base_pitch) * 0.5
    return z
```

### 3.3 Animation Planner Module（动画规划模块）

这是最核心的模块，负责计算所有小球的完整运动轨迹。

#### 3.3.1 总体流程

```python
def plan_animation(
    beat_slices: List[BeatSlice],
    fps: int = 30,
    staff_space: float = 1.0,
    bounce_height: float = 3.0
) -> List[BallKeyframe]:
    """
    从 BeatSlice 序列规划所有小球的关键帧。
    
    核心步骤：
    1. 对每个谱表独立规划
    2. 在相邻切片间计算分裂/合并
    3. 生成抛物线轨迹
    4. 处理特殊情况（连音、装饰音等）
    """
    all_keyframes = []
    
    for staff_id in [0, 1]:  # treble, bass
        staff_slices = filter_by_staff(beat_slices, staff_id)
        keyframes = plan_staff_animation(staff_slices, staff_id, fps, bounce_height)
        all_keyframes.extend(keyframes)
    
    return all_keyframes
```

#### 3.3.2 单谱表动画规划

```python
def plan_staff_animation(
    slices: List[BeatSlice],
    staff_id: int,
    fps: int,
    bounce_height: float
) -> List[BallKeyframe]:
    """为一个谱表规划完整的小球动画"""
    
    keyframes = []
    active_balls = []  # 当前活跃的球
    ball_counter = 0
    
    for i, current_slice in enumerate(slices):
        notes = current_slice.treble_notes if staff_id == 0 else current_slice.bass_notes
        n_notes = len(notes)
        n_balls = len(active_balls)
        
        next_slice = slices[i+1] if i+1 < len(slices) else None
        
        if n_balls == 0 and n_notes > 0:
            # Case 10: 首次出现，生成球
            active_balls = spawn_balls(n_notes, staff_id, ball_counter)
            ball_counter += n_notes
            
        elif n_notes > n_balls:
            # 分裂
            new_balls = split_balls(active_balls, n_notes, staff_id, ball_counter)
            ball_counter += (n_notes - n_balls)
            active_balls = new_balls
            
        elif n_notes < n_balls and n_notes > 0:
            # 合并
            active_balls = merge_balls(active_balls, n_notes)
            
        elif n_notes == 0:
            # 全部 idle，球不消失，保持飘浮
            for ball in active_balls:
                ball.mode = 'idle'
        
        # 为每个球计算当前帧的位置
        for j, ball in enumerate(active_balls):
            if n_notes > 0 and j < n_notes:
                target_note = sorted(notes, key=lambda n: n.pitch)[j]
                z_target = pitch_to_z(target_note.pitch, staff_id)
                ball.target_note = target_note
                ball.mode = 'active'
            else:
                z_target = None
                ball.mode = 'idle'
            
            # 计算帧范围
            frame_start = int(current_slice.time * fps)
            frame_end = int(next_slice.time * fps) if next_slice else frame_start + fps
            
            # 生成中间帧（抛物线插值）
            frames = generate_trajectory(
                ball, frame_start, frame_end,
                z_target, bounce_height, staff_id
            )
            ball.keyframes.extend(frames)
    
    return [ball_to_keyframe(b) for b in active_balls]
```

#### 3.3.3 分裂算法详细

```python
def split_balls(
    current_balls: List[Ball],
    target_count: int,
    staff_id: int,
    counter: int
) -> List[Ball]:
    """
    将 current_balls 分裂为 target_count 个球。
    
    策略：
    1. 计算需要新增的球数: delta = target_count - len(current_balls)
    2. 选择最适合分裂的球（优先选离多个目标音符最近的球）
    3. 被选中的球分裂，产生新球
    
    分配原则：
    - 按音高排序目标音符
    - 按当前 Z 位置排序现有球
    - 使用贪心匹配：每个球负责它最近的一组目标音符
    """
    n_current = len(current_balls)
    n_target = target_count
    
    if n_current == 0:
        return [create_ball(staff_id, counter + i) for i in range(n_target)]
    
    # 决定每个现有球分裂成几个
    splits_per_ball = distribute_evenly(n_target, n_current)
    # 例如 n_target=5, n_current=2 → splits_per_ball = [3, 2]
    # 或 n_target=3, n_current=1 → splits_per_ball = [3]
    
    new_balls = []
    for ball, n_split in zip(current_balls, splits_per_ball):
        if n_split == 1:
            new_balls.append(ball)
        else:
            children = []
            for k in range(n_split):
                child = create_ball(staff_id, counter)
                child.parent_ball_id = ball.ball_id
                child.x = ball.x
                child.y = ball.y
                child.z = ball.z  # 初始位置与父球相同
                children.append(child)
                counter += 1
            ball.child_ball_ids = [c.ball_id for c in children]
            new_balls.extend(children)
    
    return new_balls


def distribute_evenly(total: int, groups: int) -> List[int]:
    """将 total 均匀分配到 groups 组"""
    base = total // groups
    remainder = total % groups
    return [base + (1 if i < remainder else 0) for i in range(groups)]
```

#### 3.3.4 合并算法详细

```python
def merge_balls(
    current_balls: List[Ball],
    target_count: int
) -> List[Ball]:
    """
    将 current_balls 合并为 target_count 个球。
    
    策略：
    1. 按 Z 位置（音高）排序现有球
    2. 将相邻的球分组合并
    3. 合并后的球 Z 位置 = 组内球的平均 Z
    """
    n_current = len(current_balls)
    sorted_balls = sorted(current_balls, key=lambda b: b.z)
    
    # 决定分组
    merge_groups = distribute_evenly(n_current, target_count)
    # 例如 n_current=3, target=1 → [3]
    # 或 n_current=4, target=2 → [2, 2]
    
    merged_balls = []
    idx = 0
    for group_size in merge_groups:
        group = sorted_balls[idx:idx+group_size]
        idx += group_size
        
        # 合并为一个球
        merged = group[0]  # 保留第一个球的 ID
        merged.z = sum(b.z for b in group) / len(group)
        merged.mode = 'merging'
        merged_balls.append(merged)
    
    return merged_balls
```

#### 3.3.5 轨迹生成（抛物线插值）

```python
import math

def generate_trajectory(
    ball: Ball,
    frame_start: int,
    frame_end: int,
    z_target: Optional[float],
    bounce_height: float,
    staff_id: int
) -> List[Dict]:
    """
    生成小球在两个关键点之间的轨迹。
    
    如果有目标音符 (z_target)：
    - 前半段：从当前 Z 位置下落到 z_target（触碰音符）
    - 触碰帧：z = z_target（产生涟漪效果）
    - 后半段：从 z_target 弹起到 bounce_height
    
    如果无目标音符（idle）：
    - 维持抛物线巡航
    """
    frames = []
    total_frames = frame_end - frame_start
    
    if z_target is not None:
        # Active 模式：下落-触碰-弹起
        contact_frame = frame_start + total_frames // 3  # 1/3 处触碰
        
        for f in range(frame_start, frame_end):
            t = (f - frame_start) / max(total_frames, 1)
            x = ball.x + t * (frame_end - frame_start) * X_SPEED
            
            if f <= contact_frame:
                # 下落阶段：从上一个弹起高度到 z_target
                t_fall = (f - frame_start) / max(contact_frame - frame_start, 1)
                z_start = ball.z + bounce_height
                z = z_start + (z_target - z_start) * ease_in_quad(t_fall)
                emission = 3.0 + 5.0 * t_fall  # 接近时变亮
            else:
                # 弹起阶段：从 z_target 弹起
                t_rise = (f - contact_frame) / max(frame_end - contact_frame, 1)
                z = z_target + bounce_height * ease_out_quad(t_rise)
                emission = 8.0 * (1 - t_rise) + 3.0  # 远离时变暗
            
            frames.append({
                'frame': f,
                'x': x,
                'y': ball.y,
                'z': z,
                'scale': 1.0,
                'emission': emission,
                'mode': 'active' if f == contact_frame else 'transit'
            })
    else:
        # Idle 模式：抛物线巡航
        cruise_z = get_cruise_altitude(staff_id)
        for f in range(frame_start, frame_end):
            t = (f - frame_start) / max(total_frames, 1)
            x = ball.x + t * (frame_end - frame_start) * X_SPEED
            z = cruise_z + 1.5 * math.sin(t * math.pi)  # 平缓正弦波
            
            frames.append({
                'frame': f,
                'x': x,
                'y': ball.y,
                'z': z,
                'scale': 0.8,  # idle 时略小
                'emission': 2.0,  # 较暗
                'mode': 'idle'
            })
    
    return frames


def ease_in_quad(t: float) -> float:
    """二次缓入"""
    return t * t

def ease_out_quad(t: float) -> float:
    """二次缓出"""
    return 1 - (1 - t) ** 2
```

### 3.4 Blender Builder Module（Blender 构建模块）

通过 Blender MCP 的 `execute_blender_code` 工具执行 Python 代码。

#### 3.4.1 场景初始化

```python
# 通过 Blender MCP execute_blender_code 执行
SCENE_INIT_CODE = '''
import bpy
import math

# 清空场景
bpy.ops.object.select_all(action='SELECT')
bpy.ops.object.delete()

# 设置渲染参数
scene = bpy.context.scene
scene.render.engine = 'CYCLES'
scene.render.resolution_x = 1920
scene.render.resolution_y = 1080
scene.render.fps = 30
scene.frame_start = 1
scene.frame_end = {total_frames}

# 设置世界背景（夜空）
world = bpy.data.worlds.new("NightSky")
scene.world = world
world.use_nodes = True
nodes = world.node_tree.nodes
bg = nodes.get("Background")
bg.inputs["Color"].default_value = (0.01, 0.02, 0.05, 1.0)
bg.inputs["Strength"].default_value = 0.1

# 启用 Bloom（在 EEVEE 中更好看，可选切换）
# scene.render.engine = 'BLENDER_EEVEE'
# scene.eevee.use_bloom = True
# scene.eevee.bloom_threshold = 0.8
# scene.eevee.bloom_intensity = 0.5
'''
```

#### 3.4.2 五线谱构建

```python
BUILD_STAFF_CODE = '''
import bpy
from mathutils import Vector

STAFF_SPACE = 1.0
LINE_RADIUS = 0.02
TOTAL_LENGTH = {total_length}
Y_TREBLE = 2.0
Y_BASS = -2.0
STAFF_GAP = 4.0

def create_staff_line(name, x_start, x_end, y, z, radius=0.02):
    """创建一条五线谱线（使用 Curve + Bevel）"""
    curve = bpy.data.curves.new(name, type='CURVE')
    curve.dimensions = '3D'
    curve.bevel_depth = radius
    curve.bevel_resolution = 4
    
    spline = curve.splines.new('BEZIER')
    spline.bezier_points.add(1)
    
    spline.bezier_points[0].co = Vector((x_start, y, z))
    spline.bezier_points[0].handle_right_type = 'AUTO'
    spline.bezier_points[1].co = Vector((x_end, y, z))
    spline.bezier_points[1].handle_left_type = 'AUTO'
    
    obj = bpy.data.objects.new(name, curve)
    bpy.context.collection.objects.link(obj)
    
    # 金属材质
    mat = bpy.data.materials.new(name + "_mat")
    mat.use_nodes = True
    bsdf = mat.node_tree.nodes["Principled BSDF"]
    bsdf.inputs["Metallic"].default_value = 1.0
    bsdf.inputs["Roughness"].default_value = 0.3
    bsdf.inputs["Base Color"].default_value = (0.4, 0.35, 0.3, 1.0)
    obj.data.materials.append(mat)
    
    return obj

# 创建高音谱表的 5 条线
for i in range(5):
    z = i * STAFF_SPACE
    create_staff_line(f"Treble_Line_{i}", 0, TOTAL_LENGTH, Y_TREBLE, z)

# 创建低音谱表的 5 条线
for i in range(5):
    z = -(STAFF_GAP + (4-i) * STAFF_SPACE)
    create_staff_line(f"Bass_Line_{i}", 0, TOTAL_LENGTH, Y_BASS, z)

# 创建小节线
measure_width = 4.0 * STAFF_SPACE * 4  # 4/4 拍，每拍 4 个 staff space
for m in range(int(TOTAL_LENGTH / measure_width) + 1):
    x = m * measure_width
    # 高音谱小节线
    bar_curve = bpy.data.curves.new(f"Bar_{m}", type='CURVE')
    bar_curve.dimensions = '3D'
    bar_curve.bevel_depth = 0.02
    spline = bar_curve.splines.new('BEZIER')
    spline.bezier_points.add(1)
    spline.bezier_points[0].co = Vector((x, Y_TREBLE, 0))
    spline.bezier_points[0].handle_right_type = 'AUTO'
    spline.bezier_points[1].co = Vector((x, Y_TREBLE, 4*STAFF_SPACE))
    spline.bezier_points[1].handle_left_type = 'AUTO'
    bar_obj = bpy.data.objects.new(f"Bar_{m}", bar_curve)
    bpy.context.collection.objects.link(bar_obj)
'''
```

#### 3.4.3 音符构建

```python
BUILD_NOTES_CODE = '''
import bpy
from mathutils import Vector

def create_note_head(name, x, y, z, is_filled=True):
    """创建音符头"""
    if is_filled:
        # 实心音符：压扁的球
        bpy.ops.mesh.primitive_uv_sphere_add(
            radius=0.4,
            location=(x, y, z),
            scale=(1.0, 0.75, 0.4)
        )
    else:
        # 空心音符：环
        bpy.ops.mesh.primitive_torus_add(
            major_radius=0.35,
            minor_radius=0.08,
            location=(x, y, z)
        )
    
    obj = bpy.context.active_object
    obj.name = name
    
    # 深色材质
    mat = bpy.data.materials.new(name + "_mat")
    mat.use_nodes = True
    bsdf = mat.node_tree.nodes["Principled BSDF"]
    bsdf.inputs["Base Color"].default_value = (0.05, 0.05, 0.05, 1.0)
    bsdf.inputs["Roughness"].default_value = 0.8
    obj.data.materials.append(mat)
    
    return obj

def create_note_stem(name, x, y, z_bottom, z_top):
    """创建符干"""
    length = z_top - z_bottom
    z_center = (z_top + z_bottom) / 2
    
    bpy.ops.mesh.primitive_cylinder_add(
        radius=0.03,
        depth=length,
        location=(x + 0.35, y, z_center)
    )
    obj = bpy.context.active_object
    obj.name = name
    
    # 深色材质
    mat = bpy.data.materials.new(name + "_mat")
    mat.use_nodes = True
    bsdf = mat.node_tree.nodes["Principled BSDF"]
    bsdf.inputs["Base Color"].default_value = (0.05, 0.05, 0.05, 1.0)
    obj.data.materials.append(mat)
    
    return obj

# 遍历所有音符事件，创建几何体
notes_data = {notes_json}  # 从 NoteEvent 序列化的 JSON
for i, note in enumerate(notes_data):
    x = note["x_position"]
    y = note["y_position"]
    z = note["z_position"]
    
    # 创建符头
    is_filled = note["note_type"] in ["quarter", "eighth", "16th"]
    create_note_head(f"Note_{i}_head", x, y, z, is_filled)
    
    # 创建符干（全音符除外）
    if note["note_type"] != "whole":
        stem_top = z + 3.5 if z < 2.0 else z  # 低音符干朝上
        stem_bottom = z if z < 2.0 else z - 3.5  # 高音符干朝下
        create_note_stem(f"Note_{i}_stem", x, y, stem_bottom, stem_top)
'''
```

#### 3.4.4 小球创建与动画

```python
BUILD_BALLS_CODE = '''
import bpy
from mathutils import Vector

def create_ball(name, color_rgb, initial_pos):
    """创建发光小球"""
    bpy.ops.mesh.primitive_uv_sphere_add(
        radius=0.4,
        segments=32,
        ring_count=16,
        location=initial_pos
    )
    obj = bpy.context.active_object
    obj.name = name
    
    # Emission 材质（发光）
    mat = bpy.data.materials.new(name + "_mat")
    mat.use_nodes = True
    nodes = mat.node_tree.nodes
    links = mat.node_tree.links
    
    # 删除默认 BSDF
    bsdf = nodes.get("Principled BSDF")
    if bsdf:
        nodes.remove(bsdf)
    
    # 添加 Emission + Transparent 混合
    emission = nodes.new("ShaderNodeEmission")
    emission.inputs["Color"].default_value = (*color_rgb, 1.0)
    emission.inputs["Strength"].default_value = 5.0
    
    glass = nodes.new("ShaderNodeBsdfGlass")
    glass.inputs["Color"].default_value = (*color_rgb, 1.0)
    glass.inputs["Roughness"].default_value = 0.1
    
    mix = nodes.new("ShaderNodeMixShader")
    mix.inputs["Fac"].default_value = 0.3
    
    output = nodes.get("Material Output")
    links.new(emission.outputs["Emission"], mix.inputs[1])
    links.new(glass.outputs["BSDF"], mix.inputs[2])
    links.new(mix.outputs["Shader"], output.inputs["Surface"])
    
    obj.data.materials.append(mat)
    
    return obj

def apply_keyframes(obj, keyframes):
    """应用关键帧动画"""
    for kf in keyframes:
        frame = kf["frame"]
        obj.location = (kf["x"], kf["y"], kf["z"])
        obj.keyframe_insert(data_path="location", frame=frame)
        
        obj.scale = (kf["scale"], kf["scale"], kf["scale"])
        obj.keyframe_insert(data_path="scale", frame=frame)
        
        # 辉光强度动画
        mat = obj.data.materials[0]
        emission_node = None
        for node in mat.node_tree.nodes:
            if node.type == "EMISSION":
                emission_node = node
                break
        if emission_node:
            emission_node.inputs["Strength"].default_value = kf["emission"]
            emission_node.inputs["Strength"].keyframe_insert(
                data_path="default_value", frame=frame
            )

# 小球颜色定义
TREBLE_COLOR = (0.85, 0.45, 0.95)  # 粉紫色
BASS_COLOR = (0.95, 0.65, 0.15)    # 橙金色

# 创建所有小球并应用动画
balls_data = {balls_json}  # 从 BallKeyframe 序列化的 JSON
for ball_data in balls_data:
    color = TREBLE_COLOR if ball_data["staff"] == 0 else BASS_COLOR
    initial_pos = (
        ball_data["keyframes"][0]["x"],
        ball_data["keyframes"][0]["y"],
        ball_data["keyframes"][0]["z"]
    )
    
    obj = create_ball(ball_data["ball_id"], color, initial_pos)
    apply_keyframes(obj, ball_data["keyframes"])
    
    # 设置可见性范围
    obj.hide_viewport = True
    obj.hide_render = True
    obj.keyframe_insert(data_path="hide_viewport", frame=ball_data["spawn_frame"] - 1)
    obj.keyframe_insert(data_path="hide_render", frame=ball_data["spawn_frame"] - 1)
    obj.hide_viewport = False
    obj.hide_render = False
    obj.keyframe_insert(data_path="hide_viewport", frame=ball_data["spawn_frame"])
    obj.keyframe_insert(data_path="hide_render", frame=ball_data["spawn_frame"])
'''
```

#### 3.4.5 涟漪效果

```python
RIPPLE_EFFECT_CODE = '''
import bpy
from mathutils import Vector

def create_ripple(name, position, color_rgb, frame_start, duration=10):
    """在小球触碰音符瞬间创建扩散涟漪"""
    # 创建环形平面
    bpy.ops.mesh.primitive_torus_add(
        major_radius=0.1,
        minor_radius=0.02,
        location=position
    )
    ripple = bpy.context.active_object
    ripple.name = name
    
    # Emission 材质
    mat = bpy.data.materials.new(name + "_mat")
    mat.use_nodes = True
    nodes = mat.node_tree.nodes
    emission = nodes.new("ShaderNodeEmission")
    emission.inputs["Color"].default_value = (*color_rgb, 1.0)
    
    # 动画：从小到大扩散，从亮到暗
    for i in range(duration):
        f = frame_start + i
        t = i / duration
        
        # 尺寸扩大
        scale = 1.0 + t * 5.0
        ripple.scale = (scale, scale, 0.5)
        ripple.keyframe_insert(data_path="scale", frame=f)
        
        # 亮度衰减
        emission.inputs["Strength"].default_value = 10.0 * (1.0 - t)
        emission.inputs["Strength"].keyframe_insert(
            data_path="default_value", frame=f
        )
    
    # 最后隐藏
    ripple.hide_viewport = True
    ripple.hide_render = True
    ripple.keyframe_insert(data_path="hide_viewport", frame=frame_start + duration)
    ripple.keyframe_insert(data_path="hide_render", frame=frame_start + duration)

# 对每个触碰事件创建涟漪
contact_events = {contacts_json}
for event in contact_events:
    create_ripple(
        f"Ripple_{event['ball_id']}_{event['frame']}",
        (event['x'], event['y'], event['z']),
        event['color'],
        event['frame']
    )
'''
```

#### 3.4.6 相机设置

```python
CAMERA_SETUP_CODE = '''
import bpy
from mathutils import Vector
import math

# 创建相机
bpy.ops.object.camera_add(location=(0, -15, 8))
camera = bpy.context.active_object
camera.name = "MainCamera"

# 设置为活动相机
bpy.context.scene.camera = camera

# 相机跟随小球（约 30-45° 俯视角）
camera.rotation_euler = (math.radians(60), 0, 0)

# 创建空对象作为跟踪目标
bpy.ops.object.empty_add(type='PLAIN_AXES', location=(0, 0, 0))
target = bpy.context.active_object
target.name = "CameraTarget"

# 添加 Track To 约束
track = camera.constraints.new(type='TRACK_TO')
track.target = target
track.track_axis = 'TRACK_NEGATIVE_Z'
track.up_axis = 'UP_Y'

# 相机和目标跟随 X 轴移动
# 动画：相机的 X 跟随播放进度
for f in range(1, {total_frames} + 1):
    x = f * {x_speed}
    camera.location.x = x - 5  # 相机稍微靠后
    camera.keyframe_insert(data_path="location", frame=f)
    target.location.x = x + 3  # 目标稍微靠前
    target.keyframe_insert(data_path="location", frame=f)
'''
```

#### 3.4.7 谱号创建（SVG 导入）

```python
CLEF_CREATION_CODE = '''
import bpy
from mathutils import Vector
import math

def create_treble_clef(location, scale=1.0):
    """通过参数化方式创建高音谱号的近似形状"""
    curve = bpy.data.curves.new('TrebleClef', type='CURVE')
    curve.dimensions = '3D'
    curve.bevel_depth = 0.05
    curve.extrude = 0.02
    
    # 简化的高音谱号曲线（Bezier 近似）
    spline = curve.splines.new('BEZIER')
    points = [
        # (x, y, z, handle_left_x, handle_left_z, handle_right_x, handle_right_z)
        (0, 0, -1.0),    # 底部起始
        (0.3, 0, 0.5),   # 左侧上升
        (-0.2, 0, 2.0),  # 顶部环绕
        (0.4, 0, 3.5),   # 顶端
        (-0.1, 0, 2.5),  # 回落
        (0.2, 0, 1.0),   # 中部
        (0, 0, 0),       # 回到起点附近
    ]
    
    spline.bezier_points.add(len(points) - 1)
    for i, (x, y, z) in enumerate(points):
        bp = spline.bezier_points[i]
        bp.co = Vector((x * scale, y, z * scale))
        bp.handle_left_type = 'AUTO'
        bp.handle_right_type = 'AUTO'
    
    obj = bpy.data.objects.new('TrebleClef', curve)
    obj.location = location
    bpy.context.collection.objects.link(obj)
    
    # 金色材质
    mat = bpy.data.materials.new("TrebleClef_mat")
    mat.use_nodes = True
    bsdf = mat.node_tree.nodes["Principled BSDF"]
    bsdf.inputs["Base Color"].default_value = (0.85, 0.65, 0.13, 1.0)
    bsdf.inputs["Metallic"].default_value = 1.0
    bsdf.inputs["Roughness"].default_value = 0.2
    obj.data.materials.append(mat)
    
    return obj

def create_bass_clef(location, scale=1.0):
    """创建低音谱号的近似形状"""
    curve = bpy.data.curves.new('BassClef', type='CURVE')
    curve.dimensions = '3D'
    curve.bevel_depth = 0.05
    curve.extrude = 0.02
    
    spline = curve.splines.new('BEZIER')
    points = [
        (0, 0, 1.5),    # 起始点
        (0.5, 0, 2.0),  # 上部弧
        (0.3, 0, 0.5),  # 下部弧
        (-0.2, 0, 0),   # 底部
    ]
    
    spline.bezier_points.add(len(points) - 1)
    for i, (x, y, z) in enumerate(points):
        bp = spline.bezier_points[i]
        bp.co = Vector((x * scale, y, z * scale))
        bp.handle_left_type = 'AUTO'
        bp.handle_right_type = 'AUTO'
    
    obj = bpy.data.objects.new('BassClef', curve)
    obj.location = location
    bpy.context.collection.objects.link(obj)
    
    # 同样的金色材质
    mat = bpy.data.materials.new("BassClef_mat")
    mat.use_nodes = True
    bsdf = mat.node_tree.nodes["Principled BSDF"]
    bsdf.inputs["Base Color"].default_value = (0.85, 0.65, 0.13, 1.0)
    bsdf.inputs["Metallic"].default_value = 1.0
    bsdf.inputs["Roughness"].default_value = 0.2
    obj.data.materials.append(mat)
    
    return obj

# 在谱面起始处放置谱号
create_treble_clef(location=(0.5, 2.0, 0))
create_bass_clef(location=(0.5, -2.0, -9.0))
'''
```

---

## 4. Blender MCP 调用策略

### 4.1 可用的 MCP 工具

| 工具 | 功能 | 使用场景 |
|------|------|---------|
| `execute_blender_code` | 在 Blender 中执行 Python 代码 | **核心工具**：所有场景构建 |
| `get_scene_info` | 获取当前场景信息 | 调试/验证场景状态 |
| `get_object_info` | 获取特定对象信息 | 检查单个对象的属性 |
| `get_viewport_screenshot` | 截取视口截图 | 预览效果/验证结果 |
| `search_polyhaven_assets` | 搜索 PolyHaven 资产 | 获取 HDRI 天空背景 |
| `download_polyhaven_asset` | 下载 PolyHaven 资产 | 导入 HDRI |
| `set_texture` | 设置纹理 | 应用下载的纹理 |

### 4.2 执行顺序

```
Step 1: execute_blender_code → 场景初始化（清空、渲染设置、背景）
Step 2: search_polyhaven_assets → 搜索夜空 HDRI
Step 3: download_polyhaven_asset → 下载夜空 HDRI
Step 4: execute_blender_code → 构建五线谱几何体
Step 5: execute_blender_code → 放置谱号
Step 6: execute_blender_code → 放置所有音符
Step 7: execute_blender_code → 创建小球并应用关键帧动画
Step 8: execute_blender_code → 创建涟漪效果
Step 9: execute_blender_code → 设置相机和灯光
Step 10: get_viewport_screenshot → 预览效果
Step 11: execute_blender_code → 渲染动画
```

### 4.3 分批执行策略

由于 Blender MCP 的 `execute_blender_code` 需要一次性传入完整 Python 代码，对于大量音符（上千个），需要分批：

```python
BATCH_SIZE = 100  # 每批处理 100 个音符

for batch_start in range(0, len(all_notes), BATCH_SIZE):
    batch = all_notes[batch_start:batch_start + BATCH_SIZE]
    code = generate_note_creation_code(batch)
    # 调用 execute_blender_code(code=code)
```

### 4.4 错误处理

```
每次 execute_blender_code 后检查返回值：
- 成功：继续下一步
- 失败（语法错误）：修正代码重试
- 失败（内存不足）：减小批量大小
- 失败（对象已存在）：先清理再重建
```

---

## 5. 性能优化

### 5.1 几何体优化

| 优化项 | 方法 | 效果 |
|--------|------|------|
| 音符 Instance | 使用 Blender Collection Instance | 减少 90% 内存 |
| 球体细分 | segments=16 (非 32) | 面数减半 |
| Curve 分辨率 | resolution_u=6 | 谱线更轻量 |
| 远处音符 | LOD (低细节) | 减少渲染负担 |

### 5.2 动画优化

- 使用 `f-curve` 的 `BEZIER` 插值代替逐帧关键帧
- 只在关键点（触碰、分裂、合并）设置关键帧，中间由 Blender 插值
- 对于超长曲目，分段渲染后合成

### 5.3 渲染优化

- EEVEE 渲染引擎（比 Cycles 快 10-100x），Bloom 效果天然支持
- Denoiser 启用
- 简化灯光：1 个主光 + 1 个环境光
- 音符和谱线使用简单材质（非 PBR 全参数）

---

## 6. 外部依赖

### 6.1 Python 包

```
basic-pitch>=0.3.0      # Spotify MP3→MIDI 转换
music21>=9.0.0           # 音乐理论分析
pretty-midi>=0.2.10      # MIDI 文件处理
mido>=1.3.0              # MIDI I/O
numpy>=1.24.0            # 数值计算
```

### 6.2 Blender 要求

- Blender >= 3.6（推荐 4.0+）
- 已安装 blender-mcp 插件
- Blender 正在运行并连接到 MCP

### 6.3 可选资源

- PolyHaven HDRI：夜空背景
- 标准音乐字体 SVG：Bravura, Petaluma（谱号、休止符等高质量形状）

---

## 7. 未来扩展

1. **实时模式**：边播放音频边在 Blender 视口中实时显示小球动画
2. **多乐器**：支持 N 个谱表（管弦乐总谱），每个乐器一组颜色
3. **风格自定义**：用户选择小球形状（球/星/心）、轨迹样式（抛物线/直线/波浪）
4. **导出**：自动渲染并导出 MP4 视频（含音频混合）
5. **AI 增强**：使用 AI 优化轨迹平滑度、自动调整相机角度
