# Blender B vs C Review-Ball Report

## UI / Scene
- Blender B sequencer visible: `True`
- Blender C sequencer visible: `True`
- Blender B audio strips: `1`
- Blender C audio strips: `1`
- Frame range matches: `True`
- FPS matches: `True`
- Sync mode matches: `True`
- NoteHead collection count matches: `True`
- ReviewBalls collection count matches: `True`

## Ball Parity
- Treble object names match: `True` (['BallHead'] vs ['BallHead'])
- BallHead: exact keyframe parity `True`
- Bass object names match: `True` (['BallBottom', 'BallBottom_P1'] vs ['BallBottom', 'BallBottom_P1'])
- BallBottom: exact keyframe parity `True`
- BallBottom_P1: exact keyframe parity `True`

## Beat Sync
- BallHead B vs expected within ±1 frame: `True`
- BallHead C vs expected within ±1 frame: `True`
- BallBottom B vs expected within ±1 frame: `False`
- BallBottom C vs expected within ±1 frame: `False`
- BallHead contact frames B == C: `True`
- BallBottom contact frames B == C: `True`
