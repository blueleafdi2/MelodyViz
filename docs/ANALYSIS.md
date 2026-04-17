# MelodyViz — Project A 完整分析 & V3 自动化计划

## 1. Project A 结构分析 (TheDawn-complete-base.blend)

### 1.1 场景基本信息

| 属性 | 值 |
|------|-----|
| 文件 | `/Users/diwang/Documents/Blender/TheDawn-complete-base.blend` |
| 帧范围 | 1 ~ 1900 |
| FPS | 60 |
| 渲染引擎 | Cycles |
| 分辨率 | 1080×1920 (竖屏/Portrait) |
| 总对象数 | 197 |
| 材质数 | 7 |

### 1.2 Collection 结构

```
Scene Collection
├── [root] (2 objects)
│   ├── SimpleBounceCurveObject.005  ← ProjectileHead 的弹跳路径
│   └── SimpleBounceCurveObject.006  ← ProjectileBottom 的弹跳路径
│
├── Collection (5 objects)
│   ├── Light (Point, 1000W)
│   ├── ProjectileHead (CURVE) ← 弹跳球头部
│   ├── ProjectileBottom (CURVE) ← 弹跳球底部
│   ├── Taper (CURVE) ← 锥形曲线，控制弹跳球的渐变形状
│   └── SimpleBounceCurveObject.004 ← 辅助弹跳路径
│
├── Scene (4 objects)
│   ├── Area (Area Light, 15W)
│   ├── Plane (MESH, 39.17×9.68) ← 地面/背景板
│   ├── Camera (50mm, parent=CameraController)
│   └── CameraController (EMPTY) ← 相机运动控制器
│
├── NoteHeads (94 objects) ← SVG 导入的音符头
│   ├── Curve.309 ~ Curve.399 (91 个音符头曲线)
│   ├── wow, 阿尔萨斯正常, 巫妖王之前1 (3 个参考图片)
│   └── 全部 scale = 20.88, material = "NoteHeads"
│
├── NoteSymbles (91 objects) ← SVG 导入的乐谱符号（符干、符旗、拍号等）
│   ├── Curve.047 ~ Curve.079, Curve.227 ~ Curve.308
│   └── 全部 scale = 20.88, material = "Note Assets"
│
└── NoteLines (1 object) ← SVG 导入的五线谱线
    └── Curve.043 (scale = 20.88, material = "Note Assets")
```

### 1.3 关键对象详细分析

#### ProjectileHead（弹跳球头部）
- **类型**: CURVE（曲线对象，非 Mesh 球体！）
- **位置**: X=13.01, Y=0, Z=0
- **缩放**: 0.1616 (统一缩放)
- **尺寸**: 0.24 × 0.089 × 0.071
- **材质**: "Engery Trail"（Emission 着色器，纯发光）
- **修改器**: CURVE modifier → 目标 `SimpleBounceCurveObject.005`
- **动画**: "ProjectileAction", 帧 1~1900, 每个通道 17 个关键帧
  - 关键帧通道: location(xyz), rotation_euler(xyz), scale(xyz)
- **曲线设置**: 1 条样条线, bevel_depth=0.12, taper_object=Taper
- **工作原理**: 物体沿 `SimpleBounceCurveObject.005` 曲线路径移动。17 个关键帧控制物体在曲线上的偏移量，实现弹跳效果。Taper 对象给曲线一个逐渐变细的形状（尾巴效果）。

#### ProjectileBottom（弹跳球底部）
- 与 ProjectileHead 结构完全相同
- **位置**: X=11.88
- **修改器**: CURVE → `SimpleBounceCurveObject.006`
- **动画**: "ProjectileAction.001", 同样 17 个关键帧
- **差异**: 走不同的弹跳曲线路径

#### Taper（锥形控制）
- **尺寸**: 2.0 × 0.4605
- 作为 ProjectileHead 和 ProjectileBottom 的 taper_object
- 定义弹跳球的渐变形状（前端大，尾部细）

#### SimpleBounceCurveObject.005（头部弹跳路径）
- **尺寸**: 14.07 × 0.27 × 0.53
- 定义 ProjectileHead 的弹跳轨迹
- 曲线形状 = 一系列抛物线弧连接（弹跳路径）

#### SimpleBounceCurveObject.006（底部弹跳路径）
- **尺寸**: 14.32 × 0.22 × 0.53
- 定义 ProjectileBottom 的弹跳轨迹

#### Camera + CameraController
- Camera: 50mm 镜头，parent=CameraController, 4 个关键帧(帧 1-403)
- CameraController: Empty 类型, 12 个关键帧(帧 1-1747)
- 实现: CameraController 沿 X 轴移动，Camera 跟随并有局部偏移

### 1.4 材质系统

| 材质名 | 用途 | 着色器节点 |
|--------|------|-----------|
| Engery Trail | 弹跳球 | Emission 纯发光 |
| Ground Plane | 地面 | Diffuse + Glossy 混合 |
| Note Assets | 乐谱符号+五线谱 | Glossy |
| NoteHeads | 音符头 | Glossy + Gradient + ColorRamp + Emission + Math (复杂发光效果) |

### 1.5 SVG 导入参数

所有 SVG 曲线统一缩放 = **20.88**。这是导入后的缩放值，用于将 SVG 坐标系映射到 Blender 世界坐标。

---

## 2. 制作流水线分析（基于课程工具和笔记）

### 2.1 原始手动流程

```
Step 1: 获取音乐的 MIDI 文件
  └─ 来源: 网上下载 / 自己演奏录制 / 从音频转换

Step 2: MIDI → SVG 乐谱
  ├─ 方案 A: MuseScore 导入 MIDI → 导出 SVG
  └─ 方案 B: midi-to-svg.html 工具直接转换
     (位于 /tmp/polyfjord_assets/Tools/midi-to-svg.html)

Step 3: SVG → 分离音符头
  └─ NoteHeadExtractor v1.1
     (位于 /tmp/polyfjord_assets/Tools/NoteHeadExtractor-v1.1.html)
     ├─ 输入: 完整乐谱 SVG
     ├─ 输出 1: NoteHeads SVG (仅音符头的路径)
     └─ 输出 2: Rest of Sheet Music SVG (其余所有元素)

Step 4: 导入 Blender
  ├─ 导入 NoteHeads SVG → 自动创建 NoteHeads Collection
  ├─ 导入 Rest SVG → 自动创建 NoteSymbles Collection
  └─ 统一缩放至 20.88

Step 5: 设置弹跳球
  ├─ 创建 ProjectileHead (Curve + Bevel + Taper)
  ├─ 创建 ProjectileBottom (Curve + Bevel + Taper)
  ├─ 创建 SimpleBounceCurve (弹跳路径)
  └─ 应用 CURVE modifier

Step 6: 制作动画
  ├─ 关键帧: 球在弹跳曲线上的位置
  ├─ 精确对齐每个音符头的位置
  └─ 分裂/合并处理

Step 7: 相机 + 灯光 + 渲染
```

### 2.2 课程工具清单

| 工具 | 路径 | 功能 |
|------|------|------|
| midi-to-svg.html | /tmp/polyfjord_assets/Tools/ | MIDI → SVG 乐谱转换 |
| midi-to-obj.html | /tmp/polyfjord_assets/Tools/ | MIDI → OBJ 3D 对象 |
| NoteHeadExtractor-v1.1.html | /tmp/polyfjord_assets/Tools/ | SVG 分离音符头 |
| Waveform_Generator.html | /tmp/polyfjord_assets/Tools/ | 波形生成器 |
| 04 MELODY VISUALIZER.blend | /tmp/polyfjord_assets/Project Files/ | 教程模板项目 |

---

## 3. V3 自动化方案

### 3.1 全自动化流水线设计

```
MIDI 文件 (输入)
    │
    ├─ Step 1: MIDI → SVG (Python 实现 midi-to-svg 逻辑)
    │
    ├─ Step 2: SVG → NoteHeads SVG + Rest SVG (Python 实现 NoteHeadExtractor)
    │
    ├─ Step 3: Blender 导入 SVGs
    │   ├─ bpy.ops.import_curve.svg(filepath=noteheads.svg)
    │   ├─ bpy.ops.import_curve.svg(filepath=rest.svg)
    │   └─ 统一缩放 20.88
    │
    ├─ Step 4: 复制固定资产 from Project A
    │   ├─ ProjectileHead + ProjectileBottom (CURVE 对象)
    │   ├─ Taper (曲线)
    │   ├─ 材质系统 (Engery Trail, NoteHeads, Note Assets, Ground Plane)
    │   ├─ 灯光配置 (Area + Point)
    │   └─ Ground Plane
    │
    ├─ Step 5: 自动生成弹跳曲线
    │   ├─ 从 MIDI 提取每个音符的时间和位置
    │   ├─ 对应到 NoteHeads 的 X 坐标
    │   ├─ 生成抛物线弹跳路径
    │   └─ 处理分裂/合并逻辑 (复用 dev 分支代码)
    │
    ├─ Step 6: 关键帧动画
    │   ├─ ProjectileHead/Bottom 沿弹跳曲线运动
    │   ├─ 精确对齐音符节拍
    │   └─ 分裂时创建新的 Projectile 副本
    │
    └─ Step 7: 相机 + 输出
        ├─ CameraController 跟随弹跳球移动
        └─ 音频导入 Sequencer
```

---

## 4. 待确认疑问清单

### 4.1 双 Blender MCP 配置
- **当前状态**: 只有 Project A (port 9876) 有 MCP 连接
- **需要**: Project B (PID 27967) 需要启用 Blender MCP 插件，设置不同端口 (如 9877)
- **操作**: 请在第二个 Blender 中: Preferences → Add-ons → 搜索 "MCP" → 启用 → 设置端口为 9877

### 4.2 MuseScore 自动化
- **问题**: 是否直接控制 MuseScore 生成 SVG？
- **方案 A**: MuseScore CLI (`musescore -o output.svg input.mid`)
- **方案 B**: 用 midi-to-svg.html 的 JavaScript 逻辑移植到 Python
- **方案 C**: 使用 music21 等 Python 音乐库直接生成 SVG
- **建议**: 先尝试 MuseScore CLI，如果不可用则移植 midi-to-svg 逻辑

### 4.3 音乐文件
- **Project A 使用**: "The Dawn" (某首曲目)
- **需确认**: 要自动化处理的目标音乐文件是哪个？之前的 GoT 主题曲还是 The Dawn？

### 4.4 弹跳曲线精度
- **手动版本**: 17 个关键帧精确对齐音符
- **自动版本**: 需要精确知道每个音符头在 Blender 世界坐标中的位置
- **方案**: 导入 SVG 后遍历 NoteHeads 集合中每个曲线对象的包围盒中心

### 4.5 分裂/合并机制
- **Dev 分支**: 已有分裂/合并逻辑代码可复用
- **改动**: 不再用 UV Sphere 球体，改用 ProjectileHead/Bottom 曲线对象
- **技术**: 分裂时 duplicate ProjectileHead/Bottom，合并时 delete 多余副本

---

## 5. 执行计划

| 步骤 | 描述 | 依赖 | 状态 |
|------|------|------|------|
| 0 | 配置双 Blender MCP | 用户操作 | 等待 |
| 1 | MIDI → SVG 自动化 | Step 0 | 待开始 |
| 2 | SVG → NoteHeads 分离 | Step 1 | 待开始 |
| 3 | Blender SVG 导入 + 缩放 | Step 2 | 待开始 |
| 4 | 复制固定资产 A→B | Step 0 | 待开始 |
| 5 | 弹跳曲线自动生成 | Step 3 | 待开始 |
| 6 | 关键帧动画生成 | Step 5 | 待开始 |
| 7 | 相机 + 灯光 + 音频 | Step 6 | 待开始 |
| 8 | 对比验证 A vs B | Step 7 | 待开始 |
