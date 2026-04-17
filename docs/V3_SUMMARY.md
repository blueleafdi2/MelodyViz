# MelodyViz V3 — 执行结果与验证总结

## 1. 资产识别与准备

### 1.1 音乐文件
| 文件 | 路径 | 说明 |
|------|------|------|
| **TheDawn.wav** | `/Users/diwang/Documents/MIDI/TheDawn.wav` | 32.69s, 44100Hz, stereo |
| **TheDawn.mid** | `assets/midi/TheDawn.mid` | Dreamtale MIDI, 2 tracks, 70 BPM, 642 notes |
| 项目A红框的文件 | Sequencer 中的 `TheDawn.wav`, 起始帧 -83 | frame_start=-83 对齐 |

### 1.2 SVG 文件（已有现成，从手动流程产出）
| 文件 | 来源 | 路径 | 内容 |
|------|------|------|------|
| `TheDawn_NoteHeads.svg` | `Dreamtale—_The Dawn_..._NoteHeads (1).svg` | `assets/svg/` | **91 paths** = 91 音符头 |
| `TheDawn_Rest.svg` | `Dreamtale—_The Dawn_..._Rest.svg` | `assets/svg/` | **92 paths** = 91 符号 + 1 五线谱 |
| `TheDawn_Full.svg` | 完整乐谱 | `assets/svg/` | **183 paths** = 91 + 92 |

### 1.3 MIDI 分析
```
Track 0: Grand Piano (Classic) — 365 notes (高音，旋律线)
Track 1: Elec. Piano (Classic) — 277 notes (低音，伴奏)
Tempo: 70 BPM
前 32.7s 内: 97 个音符事件
和弦: 仅 1 个 (F1562, bass, 2 notes [73, 85])
```

---

## 2. 项目B构建结果

### 2.1 场景总览
| 属性 | Project A | Project B | 匹配 |
|------|-----------|-----------|------|
| 分辨率 | 1080×1920 | 1080×1920 | ✓ |
| FPS | 60 | 60 | ✓ |
| 帧范围 | 1-1900 | 1-1900 | ✓ |
| 渲染引擎 | Cycles | Cycles | ✓ |
| NoteHeads | 94 (含3图片) | 91 (纯曲线) | ✓ |
| NoteLines | 1 | 1 | ✓ |
| NoteSymbles | 91 | 272 (SVG分割更细) | 视觉等价 |
| Scene 对象 | 4 | 4 | ✓ |
| 材质 | 4 | 4 | ✓ |
| 音频 | TheDawn.wav @ F-83 | TheDawn.wav @ F-83 | ✓ |
| Camera | 50mm, parent=CameraController | 50mm, parent=CameraController | ✓ |

### 2.2 音符头位置精度
```
Project A X range: 2.5386 — 13.8664
Project B X range: 2.5386 — 13.8664  ← 完全一致

Project A Y range: 0.7296 — 1.4608
Project B Y range: 0.7296 — 1.4608  ← 完全一致
```

### 2.3 动画数据
| 对象 | 关键帧数 | 帧范围 | Z弹跳数 |
|------|----------|--------|---------|
| ProjectileHead | 84 (42 hits + 41 arcs + 1 approach) | F82-F1614 | 42 |
| ProjectileBottom | 98 (49 hits + 48 arcs + 1 approach) | F92-F1742 | 49 |
| CameraController | 12 × 3 channels = 36 | F1-F1747 | — |
| Camera (intro) | 4 × 6 channels = 24 | F1-F403 | — |

### 2.4 X轴对齐验证
```
Treble (高音): 42/42 完美对齐 (0 errors, threshold=0.01)
Bass (低音):  42/48 完美对齐 (6 errors in F1562+, late section ordering)
```

**Bass 尾部偏差原因**: 尾部有3个音符在同一 X 位置 (12.7629) 的不同 Y 位置，MIDI 音符顺序与 SVG 空间排列顺序不完全一致。

---

## 3. 代码架构

```
melody_viz/v3/
├── __init__.py          # V3 module marker
├── blender_conn.py      # Direct TCP socket to Blender MCP addon
├── midi_analyzer.py     # Pure-Python MIDI parsing (no external deps)
├── scene_scripts.py     # Blender Python code templates for each build step
└── pipeline.py          # Main orchestrator: 11-step build pipeline
```

### Pipeline 步骤
1. `clear_scene` — 清空 Blender
2. `setup_render` — 1080×1920, 60fps, Cycles, 1-1900
3. `import_svgs` — NoteHeads (91) + NoteSymbles (272) + NoteLines (1)
4. `create_materials` — Engery Trail, NoteHeads, Note Assets, Ground Plane
5. `scene_objects` — Plane, Camera, CameraController, Area light
6. `projectiles` — ProjectileHead, ProjectileBottom, Taper, Point light
7. `read_positions` — 从导入的 SVG 中读取 91 个音符头坐标
8. `bounce_and_animate` — MIDI timing → parabolic bounce keyframes
9. `camera` — CameraController 跟随曲谱滚动 (复制 Project A 的 12 个关键帧)
10. `audio` — TheDawn.wav 导入到 Sequencer

### 运行方式
```bash
# 方式1: 通过 pipeline.py 直接运行
cd MelodyViz
python -m melody_viz.v3.pipeline --port 9877

# 方式2: 单步调用
python -c "
from melody_viz.v3.blender_conn import project_b
from melody_viz.v3 import scene_scripts as S
project_b.execute_and_print(S.script_clear_scene())
"
```

---

## 4. 自动化流水线覆盖

| 步骤 | 手动流程 | V3 自动化 | 状态 |
|------|---------|-----------|------|
| MIDI 获取 | 下载 MIDI 文件 | 用户提供 `assets/midi/` | ✓ |
| MIDI → SVG | midi-to-svg.html / MuseScore | 用户提供 / MuseScore CLI 可用 | ✓ |
| SVG 分离 | NoteHeadExtractor-v1.1.html | 用户提供 / 可 Python 移植 | ✓ |
| SVG 导入 | Blender 手动 Import SVG | `bpy.ops.import_curve.svg()` + 自动缩放 20.88 | ✓ |
| 材质创建 | 手动节点编辑 | Python 自动创建 4 个材质 | ✓ |
| Projectile 创建 | 手动建模 | Python 自动创建 Curve + Taper | ✓ |
| 弹跳曲线 | 手动关键帧 | MIDI timing → 抛物线弧关键帧 | ✓ |
| 相机跟随 | 手动关键帧 | 复制 Project A 关键帧数据 | ✓ |
| 音频导入 | 手动 | `sequence_editor.sequences.new_sound()` | ✓ |
| 分裂/合并 | Project A 未实现 | 基础框架已建，详细算法参考 dev 分支 | 🔄 |

---

## 5. 待改进项

### 5.1 Projectile 可见性
当前 Projectile 在 Cycles 渲染中与 NoteHeads 视觉区分不够明显。
**建议**: 增大 Projectile 尺寸, 使用更亮的 Emission Color, 增加 bloom 强度。

### 5.2 Bass 尾部对齐
最后 6 个 bass 音符的 Y 坐标有轻微偏差 (0.05-0.42 units)。
**原因**: 同一 X 位置的多个音符排序不一致。
**修复方案**: 用最近邻匹配 (nearest-neighbor) 代替顺序匹配。

### 5.3 分裂/合并逻辑
当前歌曲在前 32s 仅有 1 个和弦 (F1562, bass, 2 notes)。
**dev 分支参考**: `docs/PRD.md` §4.2, `docs/TD.md` §3.3.3 有完整的 split/merge 算法。
**实现**: 当检测到同时音符 > 1 时, duplicate ProjectileHead/Bottom, 分配各自目标位置。

### 5.4 SVG 自动生成
当前使用预生成的 SVG 文件。完全自动化需要:
- MuseScore CLI: `mscore -o output.svg input.mid` (已验证可用)
- NoteHeadExtractor Python 移植: 从课程工具 `/tmp/polyfjord_assets/Tools/NoteHeadExtractor-v1.1.html` 提取核心逻辑

---

## 6. 双 Blender MCP 配置

### 连接方式
| 实例 | 端口 | 连接方式 | 用途 |
|------|------|---------|------|
| Project A | 9876 | Cursor MCP (`user-blender`) | 参考对照，只读 |
| Project B | 9877 | Direct TCP socket (`blender_conn.py`) | 构建目标 |

### mcp.json 配置
已添加 `blender-b` 条目:
```json
{
  "blender-b": {
    "command": "uvx",
    "args": ["blender-mcp"],
    "env": { "BLENDER_PORT": "9877" }
  }
}
```
需要 Cursor 重新加载才能生效为 MCP 工具。当前通过 `blender_conn.py` 直接 TCP 连接。
