"""角色匯出給 Unreal（也能進 Unity、Godot）：骨架網格、武器、每個動作各一個 FBX，再讀回來核對。
blender -b <out/char/名字_anim.blend> --python-exit-code 1 -P export_char.py -- <模型資料夾>
單位公分：場景單位改 0.01、資料乘 100，引擎裡骨架才不會多一層 100 倍縮放。
武器留在靜止姿勢的位置匯出（原點＝角色腳底），引擎端掛到武器骨時乘上該骨靜止姿勢的反矩陣。"""
import json
import os
import sys

import bpy
import numpy as np
from mathutils import Matrix

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import common as C  # noqa: E402
import rig as R  # noqa: E402

cfg = R.load(C.args()[0])
name, out, O, sc = cfg['name'], cfg['char'], bpy.data.objects, bpy.context.scene
arm, sk, wp = O[name + '_Rig'], O['SK_' + name], O.get(f'SM_{name}_Weapon')
arm.animation_data_create()
arm.animation_data.action = None
R.reset(arm)
assert arm.matrix_world.is_identity, '骨架物件要在原點、縮放 1'
X = Matrix.Scale(100, 4)
at = {o: o.matrix_world.copy() for o in (sk, wp) if o}
if wp:
    wp.parent = None
for o, m in at.items():
    o.data = o.data.copy()
    o.data.transform(X @ m)
    o.matrix_parent_inverse = Matrix()
    o.matrix_world = Matrix()
arm.data.transform(X)
for act in bpy.data.actions:
    for layer in act.layers:
        for strip in layer.strips:
            for bag in strip.channelbags:
                for fc in bag.fcurves:
                    if fc.data_path.endswith('.location'):
                        for k in fc.keyframe_points:
                            k.co.y *= 100
                            k.handle_left.y *= 100
                            k.handle_right.y *= 100
sc.unit_settings.system = 'METRIC'
sc.unit_settings.scale_length = .01
arm.name = 'Armature'  # UE 會把叫 Armature 的物件當容器拿掉，骨架根才會是 root


def fbx(file, objs, **k):
    bpy.ops.object.select_all(action='DESELECT')
    for o in objs:
        o.hide_set(False)
        o.select_set(True)
    bpy.context.view_layer.objects.active = objs[0]
    p = os.path.join(out, file)
    bpy.ops.export_scene.fbx(filepath=p, use_selection=True, add_leaf_bones=False, mesh_smooth_type='FACE', use_mesh_modifiers=True, bake_anim_use_nla_strips=False,
                             bake_anim_use_all_actions=False, bake_anim_simplify_factor=0, bake_anim_force_startend_keying=True, **k)
    return p


sc.frame_set(0)
files = [fbx(f'SK_{name}.fbx', [arm, sk], object_types={'ARMATURE', 'MESH'}, bake_anim=False)]
if wp:
    files.append(fbx(f'SM_{name}_Weapon.fbx', [wp], object_types={'MESH'}, bake_anim=False))
info = {}
for act in sorted(bpy.data.actions, key=lambda a: a.name):
    arm.animation_data.action = act
    n = int(act.frame_end)
    sc.frame_start, sc.frame_end = 0, n
    sc.frame_set(0)
    files.append(fbx(act.name + '.fbx', [arm], object_types={'ARMATURE'}, bake_anim=True))
    info[act.name] = dict(frames=n, seconds=round(n / sc.render.fps, 3), loop=bool(act['loop']), speed_m_per_s=round(act['v'], 4), hit_frame=act['hit'])
with open(os.path.join(out, 'anim.json'), 'w', encoding='utf8') as f:
    json.dump(info, f, ensure_ascii=False, indent=1)

# 讀回來核對：骨名、面數、動作長度、最後一格的手腳位置
bones, tris = sorted(b.name for b in arm.data.bones), sum(len(p.vertices) - 2 for p in sk.data.polygons)
want = {}
for a in info:
    arm.animation_data.action = bpy.data.actions[a]
    sc.frame_set(info[a]['frames'] // 3)
    want[a] = {b: np.array(arm.matrix_world @ arm.pose.bones[b].head) for b in ('head', 'hand_r', 'foot_l')}
bad = []
for p in files:
    old = set(O)
    bpy.ops.import_scene.fbx(filepath=p)
    new = [o for o in O if o not in old]
    r, m = next((o for o in new if o.type == 'ARMATURE'), None), next((o for o in new if o.type == 'MESH'), None)
    f = os.path.basename(p)
    if r and sorted(b.name for b in r.data.bones) != bones:
        bad.append(f + ' 骨名不同')
    if f.startswith('SK_') and (not m or sum(len(q.vertices) - 2 for q in m.data.polygons) != tris):
        bad.append(f + ' 面數不同')
    a = f[:-4]
    if a in info:
        lo, hi = r.animation_data.action.frame_range
        if round(hi - lo) != info[a]['frames']:
            bad.append(f'{f} 長度 {hi - lo}')
        sc.frame_set(round(lo) + info[a]['frames'] // 3)
        gap = max(np.abs(np.array(r.matrix_world @ r.pose.bones[b].head) - q).max() for b, q in want[a].items())
        if gap > .1:
            bad.append(f'{f} 姿勢差 {gap:.2f} cm')
    print('OUT', f, os.path.getsize(p) // 1024, 'KB')
    for o in new:
        O.remove(o)
print('EXPORT_CHECK', '不通過' if bad else '通過', bad, json.dumps(info, ensure_ascii=False), flush=True)
if bad:
    sys.exit(1)
