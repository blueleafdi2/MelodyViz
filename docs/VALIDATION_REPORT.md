# MelodyViz Validation Report

## UI / Sequencer
- Project A sequencer panel visible: `True`
- Project B sequencer panel visible: `True`
- Project A audio strips: `1`
- Project B audio strips: `1`

## Scene Parity
- Frame range matches: `True`
- FPS matches: `True`
- Sync mode matches: `True`
- NoteHead count matches reference: `True` (91 vs 91)

## Projectile Model
- Project A uses curve modifiers: `True` / `True`
- Project B uses curve modifiers: `True` / `True`
- Project A bounce curves present: `{'head': True, 'bottom': True}`
- Project B bounce curves present: `{'head': True, 'bottom': True}`
- Project B projectile instance counts: `{'ProjectileHead': 1, 'ProjectileBottom': 2}`
- ProjectileHead location X keyframes: `A=17` `B=44`
- ProjectileBottom location X keyframes: `A=17` `B=50`

## Beat Sync
- ProjectileHead: actual touchdowns `42`, expected `42`, matched `42`, missing `0`, unexpected `0`, max delta `0`, mean delta `0.0`, within ±1 frame: `True`
- ProjectileBottom: actual touchdowns `49`, expected `49`, matched `49`, missing `0`, unexpected `0`, max delta `0`, mean delta `0.0`, within ±1 frame: `True`
- ProjectileBottom expected polyphonic frames: `{1562: 2}`; actual polyphonic frames: `{1562: 2}`
