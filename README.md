# layered-3d: Concept Art → Game-Ready 3D Models

**English** | [繁體中文](README.zh-TW.md)

A Claude skill plus a set of Blender scripts. Follow it to turn concept art (or a text description) into models that go straight into Unreal, Unity or Godot:

- **Props**: towers, buildings, props, weapons (sculpted high poly → low poly → 2K textures)
- **Characters**: everything above, plus rigging, idle / walk / attack animations and FBX export

How it differs from "just ask an AI to model it": the model is rebuilt by script, layer by layer (blockout → parts → detail → materials). Every layer runs geometry checks, renders review sheets and stops for a human to approve. Stone is chiselled, wood has grain, metal has hammer marks, so the result doesn't look like toy blocks or plastic.

## Install

Requires Blender 5.x (tested on 5.3) and Python 3.10+ (`pip install pillow numpy`). If Blender is not on your PATH, set the `BLENDER` environment variable to the executable.

- Claude Code (plugin):
  ```
  /plugin marketplace add Hsiung-Shao/layered-3d
  /plugin install layered-3d@layered-3d
  ```
- Claude Code (skill only): copy `skills/concept-to-game-3d` into `~/.claude/skills/`.
- Claude.ai / desktop app: download `concept-to-game-3d.skill` from Releases and upload it.

The skill's instructions and reference docs are written in Traditional Chinese. Claude reads them fine and will work with you in your own language.

## Try an example first

```
python skills/concept-to-game-3d/scripts/run.py <example folder> stage mat --color
python skills/concept-to-game-3d/scripts/run.py <example folder> bake
```

- `skills/concept-to-game-3d/assets/example_lantern`: a rune stone lantern, about 3,000 triangles.
- `skills/concept-to-game-3d/assets/example_golem`: a stone golem with a rig and three animations, about 6,500 triangles.

Copy an example somewhere else before running it; `out/` is created inside the model folder.

## Usage

Ask Claude something like "build a game-ready 3D model from this concept art" or "rig this monster and give it a walk cycle". The skill walks it through one stage at a time and shows you a review sheet to approve at each stage.

## Pipeline

| Stage | What happens | Command |
|---|---|---|
| Spec | Read the concept, write sizes, part list, materials, triangle budget | `fit_camera.py` (with concept art) |
| L1 blockout | Big shapes and proportions only | `run.py M stage l1` |
| L2 parts | Every visible part, all attached | `run.py M stage l2` |
| L3 detail | Chiselling, cracks, wood grain, hammer marks, carved runes | `run.py M stage l3` |
| Materials | Colours, roughness, emission | `run.py M stage mat --color` |
| Low poly | Same scripts rebuilt with fewer segments | `run.py M low` |
| Bake | Low poly + textures + FBX/GLB, high vs low side-by-side check | `run.py M bake` |
| Rig* | Skeleton, weights, six extreme poses | `run.py M rig` |
| Animate* | Idle, walk, attack…, checked frame by frame | `run.py M anim` |
| Export* | Skeletal mesh, weapon, one FBX per animation, read back and verified | `run.py M export` |

\*Characters only. Any failed check exits non-zero so you never build on a broken stage.

## Limitations

- Humanoid skeletons only (Unreal Mannequin bone names); no fingers, facial rig, quadrupeds, wings or real-time cloth.
- On the engine side it only produces files and reads them back; check materials and playback in your engine yourself.
- Baking is fast with a GPU; it also runs without one, just slower.

## License

[MIT](LICENSE). Models you make with these tools are yours and are not covered by this license.

If you use Blender's official Human Base Meshes as a starting body, that asset is CC0; download it yourself and keep a record of the source.
