# MelodyViz — 测试用例文档

## 1. 测试策略

### 1.1 测试层次

```
┌─────────────────────────────────────────┐
│       E2E Tests (端到端)                 │
│  MP3 输入 → 完整动画 → 视觉验证          │
├─────────────────────────────────────────┤
│       Integration Tests (集成)           │
│  模块间数据流: Parser→Planner→Builder    │
├─────────────────────────────────────────┤
│       Unit Tests (单元)                  │
│  每个模块的独立功能验证                    │
├─────────────────────────────────────────┤
│       Blender MCP Tests (MCP 调用)       │
│  验证 execute_blender_code 的正确性       │
└─────────────────────────────────────────┘
```

### 1.2 测试工具链

| 工具 | 用途 |
|------|------|
| pytest | Python 单元测试框架 |
| Blender MCP `get_scene_info` | 验证场景状态 |
| Blender MCP `get_object_info` | 验证单个对象属性 |
| Blender MCP `get_viewport_screenshot` | 视觉回归测试 |
| 人工审查 | 动画流畅度/美感 |

---

## 2. 单元测试

### 2.1 Audio Input Module

#### TC-AI-001: MP3 转 MIDI 基本功能

```
前提：一段包含简单旋律的 MP3 文件（C 大调音阶 C4-D4-E4-F4-G4-A4-B4-C5）
步骤：调用 mp3_to_midi(audio_path)
期望：输出 MIDI 文件包含 8 个音符，音高分别为 60,62,64,65,67,69,71,72
验证：
  - 音符数量 == 8
  - 每个音符的 pitch 偏差 <= ±1 半音
  - start_time 单调递增
```

#### TC-AI-002: MIDI 文件直接解析

```
前提：标准 MIDI 文件，Type 1，2 tracks（右手+左手）
步骤：调用 parse_midi(midi_path)
期望：
  - Track 0 的音符 → staff=0 (treble)
  - Track 1 的音符 → staff=1 (bass)
  - 音符时值与 MIDI 中的 tick 值一致
```

#### TC-AI-003: 空白/静音 MP3

```
前提：一段完全静音的 MP3（10 秒）
步骤：调用 mp3_to_midi(silence.mp3)
期望：输出 MIDI 包含 0 个音符
验证：函数正常返回，不崩溃
```

#### TC-AI-004: 极短音频

```
前提：0.5 秒的单音 MP3
步骤：调用 mp3_to_midi(short.mp3)
期望：至少检测到 1 个音符
```

#### TC-AI-005: 多乐器 MIDI

```
前提：包含 4 个 track 的 MIDI（钢琴+弦乐+木管+打击乐）
步骤：调用 parse_midi(multi_track.midi)
期望：打击乐 track 被过滤，其他 3 个 track 正确解析
```

### 2.2 Staff Assignment（谱表分配）

#### TC-SA-001: 简单左右手分配

```
前提：音符序列 [C3, E3, G3, C4, E4, G4, C5]
步骤：assign_staff(notes, split_pitch=60)
期望：
  - C3(48), E3(52), G3(55) → staff=1 (bass)
  - C4(60), E4(64), G4(67), C5(72) → staff=0 (treble)
```

#### TC-SA-002: 中央 C 附近的边界

```
前提：音符 B3(59) 和 C4(60)
步骤：assign_staff(notes, split_pitch=60)
期望：B3 → bass, C4 → treble
```

#### TC-SA-003: 所有音符在同一侧

```
前提：所有音符 > C4（纯高音旋律）
步骤：assign_staff(notes)
期望：所有音符 → treble，bass 谱表为空
```

### 2.3 Beat Slice（节拍切片）

#### TC-BS-001: 同时发声的和弦

```
前提：三个音符 start_time 差异 < 5ms
步骤：group_into_slices(notes, quantize=50ms)
期望：三个音符归入同一个 BeatSlice
```

#### TC-BS-002: 快速连续音符不应合并

```
前提：两个音符 start_time 差异 = 100ms
步骤：group_into_slices(notes, quantize=50ms)
期望：两个音符分属不同的 BeatSlice
```

#### TC-BS-003: 复杂节奏（附点 + 切分）

```
前提：一段包含附点四分音符和切分节奏的旋律
步骤：group_into_slices(notes)
期望：每个独立时间点对应一个 BeatSlice，附点音符的持续时间正确计算
```

### 2.4 Pitch → Z 坐标映射

#### TC-PZ-001: 高音谱标准音高

```
前提：E4(64), F4(65), G4(67), A4(69), B4(71)
步骤：对每个音高调用 pitch_to_z(pitch, staff=0)
期望：
  - E4(64) → z=0.0 (第1线)
  - F4(65) → z=0.5 (第1间)
  - G4(67) → z=1.5 (第2线) [注：G4 在第2线]
  - A4(69) → z=2.5 (第3间)
  - B4(71) → z=3.5 (第3线)
验证：z 值单调递增，间距 = 0.5 per semitone
```

#### TC-PZ-002: 低音谱标准音高

```
前提：G2(43), A2(45), B2(47)
步骤：pitch_to_z(pitch, staff=1)
期望：z 值正确反映低音谱位置，且所有值 < 高音谱最低值
```

#### TC-PZ-003: 加线 (Ledger Lines)

```
前提：C4(60) — 中央 C（需要加线）
步骤：pitch_to_z(60, staff=0)
期望：z = -2.0 (低于第1线两个线间距)
```

---

## 3. 小球行为测试（Animation Planner）

### 3.1 基本运动

#### TC-BM-001: 单球单音符触碰

```
前提：
  - 高音谱上 BeatSlice[0] 有 1 个音符 (C5, z=6.0)
  - BeatSlice[1] 有 1 个音符 (E5, z=8.0)
步骤：plan_staff_animation(slices, staff=0)
期望：
  - 生成 1 个 BallKeyframe
  - 球在 slice[0] 时间触碰 z=6.0
  - 在两个 slice 之间有抛物线轨迹
  - 球在 slice[1] 时间触碰 z=8.0
验证：
  - keyframes 中存在 z=6.0 的帧
  - 抛物线最高点 > max(6.0, 8.0) + bounce_height
  - X 始终单调递增
```

#### TC-BM-002: 单球休止符（idle）

```
前提：
  - BeatSlice[0] 有 1 个音符
  - BeatSlice[1] 无音符（休止）
  - BeatSlice[2] 有 1 个音符
步骤：plan_staff_animation(slices, staff=0)
期望：
  - 球在 slice[1] 期间处于 idle 模式
  - Z 值保持在巡航高度（不下落）
  - 辉光减弱 (emission < 5)
  - X 继续前进
```

#### TC-BM-003: X 轴同步验证

```
前提：
  - 高音谱有 3 个球
  - 低音谱有 2 个球
  - 在同一时刻
步骤：获取所有球在帧 F 的 X 坐标
期望：
  - treble_ball_0.x == treble_ball_1.x == treble_ball_2.x
  - bass_ball_0.x == bass_ball_1.x
  - treble_balls.x == bass_balls.x（所有球 X 相同）
```

### 3.2 分裂测试

#### TC-SP-001: 1 球 → 2 球

```
前提：
  - BeatSlice[0]: 高音谱 1 个音符
  - BeatSlice[1]: 高音谱 2 个音符 (同时发声和弦)
步骤：plan_staff_animation(slices, staff=0)
期望：
  - slice[0] 到 slice[1] 之间，球数从 1 变为 2
  - 分裂发生在接近 slice[1] X 位置的地方
  - 两个新球分别移向各自目标 Z 位置
  - 分裂前有膨胀动画 (scale > 1.0)
  - 分裂后两球各自 scale 恢复 1.0
```

#### TC-SP-002: 1 球 → 3 球

```
前提：BeatSlice[1] 有 3 个音符
步骤：plan_staff_animation
期望：
  - 生成 3 个球
  - 3 个球按音高排序分别对应 3 个音符
  - 分裂动画包含膨胀和散射
```

#### TC-SP-003: 2 球 → 3 球（部分分裂）

```
前提：
  - BeatSlice[0]: 2 个音符 → 2 个球
  - BeatSlice[1]: 3 个音符
步骤：plan_staff_animation
期望：
  - 其中 1 个球分裂为 2（距目标音高更近的球分裂）
  - 另 1 个球保持不变
  - 最终 3 个球对应 3 个音符
验证：split_balls([2 balls], target=3) 的分配逻辑
```

#### TC-SP-004: 1 球 → 5 球（大和弦）

```
前提：BeatSlice[1] 有 5 个音符（五音和弦）
步骤：plan_staff_animation
期望：
  - 球分裂为 5 个
  - 可以分阶段（先 1→2，再各自再分）
  - 所有 5 个球在触碰时间到达各自位置
```

### 3.3 合并测试

#### TC-MG-001: 2 球 → 1 球

```
前提：
  - BeatSlice[0]: 2 个音符 → 2 个球
  - BeatSlice[1]: 1 个音符
步骤：plan_staff_animation
期望：
  - 2 球在 slice[1] 前合并为 1
  - 合并后球的 Z 位置 = 目标音符的 Z
  - 合并有"吸引"动画（两球靠拢→融合）
```

#### TC-MG-002: 3 球 → 1 球

```
前提：3 个球 → 1 个音符
期望：三球依次或同时合并为 1
```

#### TC-MG-003: 3 球 → 2 球（部分合并）

```
前提：3 个球 → 2 个音符
期望：
  - 音高相近的 2 个球合并为 1
  - 剩余 1 个球保持
  - 最终 2 个球分别对应 2 个音符
```

#### TC-MG-004: 4 球 → 1 球（大幅合并）

```
前提：4 个球 → 1 个音符
期望：4 球全部合并为 1，动画平滑自然
```

### 3.4 混合状态测试

#### TC-MX-001: 连续分裂-合并-分裂

```
前提：
  slice[0]: 1 note → 1 ball
  slice[1]: 3 notes → split to 3
  slice[2]: 1 note → merge to 1
  slice[3]: 2 notes → split to 2
步骤：plan_staff_animation
期望：
  - 球数变化: 1→3→1→2
  - 每次转换都有正确的分裂/合并动画
  - 球的 ID 追踪正确（parent/child 关系）
```

#### TC-MX-002: 双谱表不对称

```
前提：
  高音谱: [1 note, 3 notes, 1 note]
  低音谱: [2 notes, 1 note, 4 notes]
步骤：plan_animation(slices)
期望：
  - 两个谱表独立规划
  - 所有时刻两组球的 X 值完全相同
  - treble balls: 1→3→1
  - bass balls: 2→1→4
```

#### TC-MX-003: 一谱有音符，另一谱休止

```
前提：
  高音谱 slice[1]: 2 notes (active)
  低音谱 slice[1]: 0 notes (rest)
步骤：plan_animation
期望：
  - 高音球: active 态，触碰音符
  - 低音球: idle 态，ring 形在空中
  - X 值仍然同步
```

### 3.5 特殊音符测试

#### TC-SN-001: 连音线（Tie）

```
前提：C5 四分音符 tied to C5 四分音符（共持续 2 拍）
步骤：plan_staff_animation
期望：
  - 球在第一个音符触碰后不弹起
  - 保持在 Z = pitch_to_z(C5) 位置持续 2 拍
  - 辉光持续脉动（而非恒定）
  - 2 拍后才弹起
```

#### TC-SN-002: 装饰音（Grace Note）

```
前提：D5 前有装饰音 C5
步骤：plan_staff_animation
期望：
  - 球极快触碰 C5 位置（停留 < 0.05 秒）
  - 然后立即移向 D5 位置
  - 视觉上是一个"抖动"
```

#### TC-SN-003: 琶音（Arpeggio）

```
前提：C-E-G 和弦标记为琶音（非同时发声）
步骤：plan_staff_animation
期望：
  - 球不是同时分裂到 3 个位置
  - 而是依次：先触碰 C，再触碰 E，最后触碰 G
  - 时间间隔 = 琶音速度
```

#### TC-SN-004: 力度变化

```
前提：音符序列 velocity 从 40 → 80 → 120
步骤：plan_staff_animation
期望：
  - velocity=40: ball radius=0.3, emission=3
  - velocity=80: ball radius=0.4, emission=6
  - velocity=120: ball radius=0.5, emission=10
```

---

## 4. Blender MCP 集成测试

### 4.1 场景构建验证

#### TC-BL-001: 五线谱创建

```
步骤：
  1. execute_blender_code(SCENE_INIT_CODE)
  2. execute_blender_code(BUILD_STAFF_CODE)
  3. get_scene_info()
验证：
  - 场景包含 10 条 Curve 对象（5 高音线 + 5 低音线）
  - 对象命名: "Treble_Line_0" ~ "Treble_Line_4", "Bass_Line_0" ~ "Bass_Line_4"
  - 每条线的 bevel_depth = 0.02
```

#### TC-BL-002: 音符放置

```
步骤：
  1. 构建场景后 execute_blender_code(BUILD_NOTES_CODE) 放置 10 个音符
  2. get_scene_info()
验证：
  - 场景中存在 10 个 Note_*_head 对象
  - 对应的 Note_*_stem 对象（全音符除外）
  - 每个音符的 location 与计算的 x_position, z_position 一致
```

#### TC-BL-003: 小球创建与动画

```
步骤：
  1. execute_blender_code(BUILD_BALLS_CODE) 创建 2 个球
  2. get_object_info("treble_ball_0")
验证：
  - 对象存在
  - 材质包含 Emission 节点
  - 存在 location 关键帧
  - 关键帧数量 > 0
```

#### TC-BL-004: 视觉效果截图验证

```
步骤：
  1. 完成所有场景构建
  2. 设置帧到某个小球触碰音符的时刻
  3. get_viewport_screenshot(max_size=1000)
验证：
  - 截图中可见五线谱线
  - 可见发光球体
  - 球体位于预期的音符位置附近
```

### 4.2 MCP 工具健壮性

#### TC-BL-005: execute_blender_code 错误处理

```
步骤：执行包含语法错误的代码
期望：返回包含错误信息的结果，不崩溃
```

#### TC-BL-006: 大批量对象创建

```
步骤：一次创建 500 个音符对象
期望：
  - 执行成功（不超时）
  - get_scene_info 显示 500 个对象
  - 如果超时，需要分批处理
```

#### TC-BL-007: 重复执行幂等性

```
步骤：
  1. execute_blender_code(BUILD_STAFF_CODE)
  2. 再次执行 execute_blender_code(BUILD_STAFF_CODE)
期望：
  - 第二次执行不产生重复对象
  - 或代码中有清理逻辑
```

---

## 5. 端到端测试

### 5.1 经典曲目测试

#### TC-E2E-001: 简单旋律 —— "小星星"

```
输入：Twinkle Twinkle Little Star MIDI
特点：单旋律，无和弦，节奏简单
期望：
  - 2 个球（高音 1 + 低音 1）
  - 无分裂/合并
  - 球精确在每个音符时触碰
  - 渲染效果清晰流畅
```

#### TC-E2E-002: 简单钢琴曲 —— 贝多芬 "致爱丽丝" 开头

```
输入：Für Elise MIDI (前 16 小节)
特点：右手快速跑动，左手简单和弦
期望：
  - 高音谱球: 单球连续触碰（无分裂，因为右手是单旋律线）
  - 低音谱球: 每小节和弦时分裂为 2-3 个，然后合并
  - 速度匹配 (约 BPM=70)
```

#### TC-E2E-003: 复杂和弦 —— 肖邦练习曲 Op.10 No.1

```
输入：Chopin Etude Op.10 No.1 MIDI
特点：右手大跨度分解和弦，左手八度
期望：
  - 高音谱球: 频繁分裂/合并（琶音段落）
  - 低音谱球: 分裂为 2（八度）
  - 高速运动平滑
```

#### TC-E2E-004: MP3 输入 —— 流行歌钢琴伴奏

```
输入：一段钢琴伴奏 MP3
特点：需要 MP3→MIDI 转换
期望：
  - basic-pitch 正确检测主要音符
  - 谱表分配合理
  - 动画整体匹配音乐节奏（允许少量偏差）
```

### 5.2 边界场景端到端测试

#### TC-E2E-005: 极快速度 (BPM=200+)

```
输入：高 BPM 曲目
期望：
  - 球移动速度极快但不失帧
  - 分裂/合并动画缩短
  - 不出现球"穿过"音符的情况
```

#### TC-E2E-006: 极慢速度 (BPM=40)

```
输入：柔板 (Adagio) 曲目
期望：
  - 球移动缓慢，抛物线弧度大
  - 触碰动画有足够的停留时间
  - 不出现长时间无事发生的空白
```

#### TC-E2E-007: 长时间休止后恢复

```
输入：包含 4 小节全休止的曲目
期望：
  - 休止期间球保持 idle 态飘浮
  - 休止结束后球正确触碰下一个音符
  - idle 到 active 的过渡自然
```

#### TC-E2E-008: 极密集段落

```
输入：快速的十六分音符连续段落（每拍 4 个音符）
期望：
  - 球的触碰频率 = 每拍 4 次
  - 不出现球来不及弹起的问题
  - 辉光效果不过度叠加
```

---

## 6. 视觉回归测试

### 6.1 截图对比

对于每个测试用例的关键帧，使用 `get_viewport_screenshot` 捕获截图，与基准图（golden image）进行像素级对比。

```python
def visual_regression_test(test_name, frame_number, tolerance=0.05):
    """
    视觉回归测试
    tolerance: 允许的像素差异百分比 (0.05 = 5%)
    """
    # 1. 设置帧
    execute_blender_code(f"bpy.context.scene.frame_set({frame_number})")
    
    # 2. 截图
    current = get_viewport_screenshot(max_size=800)
    
    # 3. 与基准图对比
    golden = load_golden_image(f"golden/{test_name}_frame_{frame_number}.png")
    diff = compare_images(current, golden)
    
    assert diff < tolerance, f"Visual diff {diff:.2%} exceeds tolerance {tolerance:.2%}"
```

### 6.2 需要截图验证的关键帧

| 场景 | 帧描述 | 检查项 |
|------|--------|--------|
| 乐曲开头 | 球飞入第一个音符 | 球可见，有尾迹 |
| 单音触碰 | 球恰好在音符上 | Z 位置正确 |
| 和弦分裂 | 分裂为 3 个球 | 3 个球可见 |
| 合并 | 3 球合并为 1 | 动画自然 |
| 休止段 | 球在空中 idle | ring 形可见 |
| 双谱同时 | 粉紫+橙金同时活跃 | 两组颜色区分 |
| 密集段落 | 多球同时活跃 | 不重叠/穿模 |
| 乐曲结尾 | 球渐隐消失 | 辉光衰减 |

---

## 7. 性能测试

#### TC-PF-001: 短曲（30 秒，~100 音符）

```
期望：
  - 场景构建时间 < 30 秒
  - Blender 视口帧率 > 24 fps
  - 总对象数 < 500
```

#### TC-PF-002: 中等长度（3 分钟，~1000 音符）

```
期望：
  - 场景构建时间 < 3 分钟
  - Blender 视口帧率 > 15 fps
  - Instance 优化启用
```

#### TC-PF-003: 长曲（10 分钟，~5000 音符）

```
期望：
  - 场景构建时间 < 10 分钟
  - 分批构建不超时
  - 内存使用 < 4 GB
```

---

## 8. 测试数据准备

### 8.1 MIDI 测试文件

| 文件名 | 内容 | 用途 |
|--------|------|------|
| `test_single_note.mid` | 单个 C4 全音符 | 最简单场景 |
| `test_scale.mid` | C 大调音阶上下行 | 基本运动 |
| `test_chord.mid` | C-E-G 三音和弦 | 分裂测试 |
| `test_chord_sequence.mid` | 和弦序列 C→F→G→C | 分裂+合并 |
| `test_two_hands.mid` | 简单双手钢琴 | 双谱表 |
| `test_rest.mid` | 包含全休止小节 | idle 态 |
| `test_tie.mid` | 包含连音线 | 长按 |
| `test_grace.mid` | 包含装饰音 | 快速触碰 |
| `test_dynamics.mid` | velocity 从 pp 到 ff | 力度变化 |
| `test_tempo_change.mid` | BPM 从 80 渐变到 120 | 速度变化 |

### 8.2 测试数据生成脚本

```python
import pretty_midi

def generate_test_midi(name: str, notes_spec: list, bpm: float = 120):
    """
    生成测试用 MIDI 文件
    notes_spec: [(pitch, start_beat, duration_beats, velocity), ...]
    """
    midi = pretty_midi.PrettyMIDI(initial_tempo=bpm)
    piano = pretty_midi.Instrument(program=0)
    
    beat_duration = 60.0 / bpm
    
    for pitch, start_beat, dur_beats, vel in notes_spec:
        note = pretty_midi.Note(
            velocity=vel,
            pitch=pitch,
            start=start_beat * beat_duration,
            end=(start_beat + dur_beats) * beat_duration
        )
        piano.notes.append(note)
    
    midi.instruments.append(piano)
    midi.write(f"test_data/{name}.mid")

# 生成各测试文件
generate_test_midi("test_single_note", [(60, 0, 4, 80)])
generate_test_midi("test_scale", [
    (60, 0, 1, 80), (62, 1, 1, 80), (64, 2, 1, 80), (65, 3, 1, 80),
    (67, 4, 1, 80), (69, 5, 1, 80), (71, 6, 1, 80), (72, 7, 1, 80),
])
generate_test_midi("test_chord", [
    (60, 0, 4, 80), (64, 0, 4, 80), (67, 0, 4, 80),  # C-E-G 同时
])
```

---

## 9. 验收标准

### 必须通过 (P0)

- [ ] TC-AI-001: MP3 基本转换
- [ ] TC-AI-002: MIDI 直接解析
- [ ] TC-SA-001: 简单谱表分配
- [ ] TC-BS-001: 和弦识别
- [ ] TC-BM-001: 单球触碰
- [ ] TC-BM-003: X 轴同步
- [ ] TC-SP-001: 1→2 分裂
- [ ] TC-MG-001: 2→1 合并
- [ ] TC-BL-001: 五线谱创建
- [ ] TC-BL-003: 小球动画
- [ ] TC-E2E-001: 小星星端到端

### 应该通过 (P1)

- [ ] TC-SP-002: 1→3 分裂
- [ ] TC-SP-003: 2→3 部分分裂
- [ ] TC-MG-002: 3→1 合并
- [ ] TC-MX-001: 连续分裂合并
- [ ] TC-MX-002: 双谱表不对称
- [ ] TC-SN-001: 连音线
- [ ] TC-E2E-002: 致爱丽丝
- [ ] TC-PF-001: 短曲性能

### 可以通过 (P2)

- [ ] TC-SN-002: 装饰音
- [ ] TC-SN-003: 琶音
- [ ] TC-SN-004: 力度变化
- [ ] TC-E2E-003: 肖邦练习曲
- [ ] TC-E2E-004: MP3 输入
- [ ] TC-PF-002: 中等长度性能
