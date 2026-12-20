"""角色綁定：骨架（UE Mannequin 骨名）、權重、武器分離、極限姿勢測試。
blender -b <out/game/名字_game.blend> --python-exit-code 1 -P rig.py -- <模型資料夾> [--no-shots]
讀 <資料夾>/rig.json（格式見 assets/templates/rig.json 與 references/character.md），
輸出 out/char/<名字>_rig.blend、pose_*.png。角色面朝 -Y，左手在 +X，腳底 Z=0。"""
import fnmatch
import json
import math
import os
import sys

import bmesh
import bpy
import numpy as np
from mathutils import Matrix, Vector
from mathutils.bvhtree import BVHTree
from mathutils.kdtree import KDTree

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import common as C  # noqa: E402

V = Vector
HELP = ('shoulder_01', 'shoulder_02')


# ── 骨架 ──
def load(folder):
    cfg = C.load(folder)
    with open(os.path.join(folder, 'rig.json'), encoding='utf8') as f:
        cfg['rig'] = json.load(f)
    cfg['char'] = os.path.join(cfg['out'], 'char')
    os.makedirs(cfg['char'], exist_ok=True)
    return cfg


def joint(cfg, name, side='l'):
    p = cfg['rig']['joints'][name]
    return V((p[0] if side == 'l' else -p[0], p[1], p[2]))


def bone_list(cfg):
    J = lambda n, s='l': joint(cfg, n, s)
    L = [('root', V(), V((0, .12 * cfg['height'], 0)), None), ('pelvis', J('pelvis'), J('spine_01'), 'root')]
    chain = ['spine_01', 'spine_02', 'spine_03', 'neck_01', 'head', 'head_top']
    for a, b, p in zip(chain, chain[1:], ['pelvis'] + chain):
        L.append((a, J(a), J(b), p))
    organic = cfg['rig'].get('shoulder_helpers', True)
    for s in 'lr':
        q = lambda n: J(n, s)
        L += [('clavicle_' + s, q('clavicle'), q('shoulder'), 'spine_03'), ('upperarm_' + s, q('shoulder'), q('elbow'), 'clavicle_' + s),
              ('lowerarm_' + s, q('elbow'), q('wrist'), 'upperarm_' + s), ('hand_' + s, q('wrist'), q('hand_tip'), 'lowerarm_' + s),
              ('thigh_' + s, q('hip'), q('knee'), 'pelvis'), ('calf_' + s, q('knee'), q('ankle'), 'thigh_' + s),
              ('foot_' + s, q('ankle'), q('ball'), 'calf_' + s), ('ball_' + s, q('ball'), q('toe'), 'foot_' + s)]
        if organic:  # 肩膀過渡骨：跟著上臂轉 1/3、2/3，手舉高時肩頭和腋下才不會塌
            L += [(f'{h}_{s}', q('shoulder'), q('shoulder').lerp(q('elbow'), .4), 'clavicle_' + s) for h in HELP]
    L += [(e['name'], V(e['head']), V(e['tail']), e['parent']) for e in cfg['rig'].get('extra_bones', [])]
    w = cfg['rig'].get('weapon')
    if w:
        L.append((w['bone'], V(w['grip']), V(w['grip']) + V(w['axis']).normalized() * .1 * cfg['height'], 'hand_' + w['bone'][-1]))
    return L


def build_armature(cfg):
    n = cfg['name'] + '_Rig'
    arm = bpy.data.objects.new(n, bpy.data.armatures.new(n))
    bpy.context.scene.collection.objects.link(arm)
    bpy.context.view_layer.objects.active = arm
    bpy.ops.object.mode_set(mode='EDIT')
    for name, a, b, par in bone_list(cfg):
        if (b - a).length < 1e-4:
            sys.exit(f'RIG_FAILED {name} 頭尾重疊，檢查 rig.json 的 joints')
        e = arm.data.edit_bones.new(name)
        e.head, e.tail = a, b
        # 滾轉統一，左右同一個角度代表同一種彎法
        e.align_roll(V((0, -1, 0)) if abs((b - a).normalized().y) < .8 else V((0, 0, 1)))
        if par:
            e.parent = arm.data.edit_bones[par]
    bpy.ops.object.mode_set(mode='OBJECT')
    for b in arm.pose.bones:
        b.rotation_mode = 'QUATERNION'
    arm['no_heat'] = [e['name'] for e in cfg['rig'].get('extra_bones', [])]
    return arm


# ── 權重 ──
def part_of_vertex(o):
    """每個頂點屬於哪個零件（bake.py 存在面上）。"""
    names = json.loads(o['parts']) if 'parts' in o else [o.name]
    f = np.zeros(len(o.data.polygons), int)
    if 'part' in o.data.attributes:
        o.data.attributes['part'].data.foreach_get('value', f)
    v = np.zeros(len(o.data.vertices), int)
    for p, k in zip(o.data.polygons, f):
        for i in p.vertices:
            v[i] = k
    return names, v, f


def only(o, faces, name):
    """只留某些面的複本，重疊點合併。"""
    g = bpy.data.objects.new(name, o.data.copy())
    bpy.context.scene.collection.objects.link(g)
    bm = bmesh.new()
    bm.from_mesh(g.data)
    bmesh.ops.delete(bm, geom=[f for f in bm.faces if f.index not in faces], context='FACES')
    bmesh.ops.remove_doubles(bm, verts=bm.verts[:], dist=1e-5)
    bm.to_mesh(g.data)
    bm.free()
    return g


def skin_weights(cfg, o, arm, names, f, rigid):
    """身體算熱力權重，其他軟零件（皮帶、布、毛）取最近的皮膚權重，貼著皮膚動。"""
    soft = {i: int((f == i).sum()) for i in set(f.tolist()) - set(rigid)}
    want = cfg['rig'].get('skin')
    skin = [i for i in soft if any(fnmatch.fnmatch(names[i], p) for p in want)] if want else [max(soft, key=soft.get)]
    if not skin:
        sys.exit(f'RIG_FAILED skin {want} 找不到零件；現有零件：{names}')
    print('RIG 皮膚零件', [names[i] for i in skin], '，跟著皮膚動', [names[i] for i in soft if i not in skin])
    keep = set(np.where(np.isin(f, skin))[0].tolist())
    for closed in (False, True):
        g = only(o, keep, 'SkinProxy')
        if closed:  # 身體有破口或自交時熱力法會整隻失敗：換成封閉的替身算，再抄回來
            bm = bmesh.new()
            bm.from_mesh(g.data)
            bmesh.ops.holes_fill(bm, edges=[e for e in bm.edges if e.is_boundary], sides=0)
            bm.to_mesh(g.data)
            bm.free()
            m = g.modifiers.new('R', 'REMESH')
            m.mode, m.voxel_size = 'VOXEL', cfg['height'] / 140
            me = bpy.data.meshes.new_from_object(g.evaluated_get(bpy.context.evaluated_depsgraph_get()))
            g.modifiers.clear()
            g.data = me
        W = heat(g, arm)
        A = np.stack([W[k] for k in W], 1)
        good = A.sum(1) > .5
        co = np.array([v.co for v in g.data.vertices])
        bpy.data.objects.remove(g)
        if good.mean() > .98:
            break
    else:
        sys.exit('RIG_FAILED 熱力權重算不出來，檢查骨頭是不是在身體裡面')
    print('RIG 權重來源', '封閉替身' if closed else '原網格', '有效 %.1f%%' % (100 * good.mean()))
    K = list(W)
    main = np.array(K)[A.argmax(1)]

    def near(pre, deny=()):
        """只從主要歸這些骨管的皮膚取樣，裙布才不會被垂在旁邊的手抓走。"""
        use = [i for i in np.where(good)[0] if (not pre or main[i].startswith(tuple(pre))) and not main[i].startswith(deny)]
        if not use and not pre and deny:  # 能跟的只有手或頭（例如零件全掛在頭上）：不排除
            return near(None)
        if not use:
            sys.exit(f'RIG_FAILED follow {pre} 沒有對應的皮膚，骨名要用 {sorted(set(main))}')
        t = KDTree(len(use))
        for i in use:
            t.insert(co[i], int(i))
        t.balance()
        return t
    any_ = near(None)
    out, B = np.zeros((len(o.data.vertices), A.shape[1])), A.copy()
    owner = np.zeros(len(o.data.vertices), int)
    for p, k in zip(o.data.polygons, f):
        owner[list(p.vertices)] = k
    for k in soft:
        pre = next((v for pat, v in cfg['rig'].get('follow', {}).items() if fnmatch.fnmatch(names[k], pat)), None)
        arms = ('lowerarm', 'hand', 'head')
        t = near(pre) if pre else any_
        hang = None if pre or k in skin else near(None, arms)
        ok = np.array([not pre or n.startswith(tuple(pre)) for n in K])
        free = np.array([not n.startswith(arms) for n in K])
        for j in np.where(owner == k)[0]:
            p, allow = o.data.vertices[int(j)].co, ok
            q = t.find_n(p, 4)
            if hang and q[0][2] > .015 * cfg['height']:  # 指甲、護腕貼著皮膚就跟皮膚；懸垂的布不跟手臂
                q, allow = hang.find_n(p, 4), free
            w = np.array([1 / (d + 1e-5) for _, _, d in q])
            out[j] = (B[[i for _, i, _ in q]] * (w / w.sum())[:, None]).sum(0) * allow
    return {k: out[:, i] for i, k in enumerate(K)}


def heat(o, arm):
    """熱力自動權重。過渡骨、武器、root、額外骨不參加。"""
    skip = {'root', *(h + s for h in HELP for s in ('_l', '_r'))} | {b.name for b in arm.data.bones if b.name.startswith('weapon')} | set(arm.get('no_heat', []))
    for b in arm.data.bones:
        b.use_deform = b.name not in skip
    bpy.ops.object.select_all(action='DESELECT')
    o.select_set(True)
    arm.select_set(True)
    bpy.context.view_layer.objects.active = arm
    bpy.ops.object.parent_set(type='ARMATURE_AUTO')
    W = {b.name: np.zeros(len(o.data.vertices)) for b in arm.data.bones}
    nm = {g.index: g.name for g in o.vertex_groups}
    for v in o.data.vertices:
        for g in v.groups:
            W[nm[g.group]][v.index] = g.weight
    o.modifiers.clear()
    o.vertex_groups.clear()
    o.parent = None
    return W


def limit(W, keep=4):
    """每點最多 4 根骨、總和 1（遊戲引擎的限制）。"""
    K = list(W)
    A = np.stack([W[k] for k in K], 1)
    A[A < .01] = 0
    order = np.argsort(A, 1)[:, :-keep]
    np.put_along_axis(A, order, 0, 1)
    s = A.sum(1, keepdims=True)
    return {k: A[:, i] / np.maximum(s[:, 0], 1e-9) for i, k in enumerate(K)}, np.where(s[:, 0] < .5)[0]


def weights(cfg, o, arm):
    names, pv, pf = part_of_vertex(o)
    rigid = {}
    for pat, bone in cfg['rig'].get('rigid', {}).items():
        hit = [i for i, n in enumerate(names) if fnmatch.fnmatch(n, pat)]
        if not hit:
            sys.exit(f'RIG_FAILED rigid 的 {pat} 找不到零件；現有零件：{names}')
        if bone not in arm.data.bones:
            sys.exit(f'RIG_FAILED rigid 指到不存在的骨 {bone}')
        rigid.update({i: bone for i in hit})
    n = len(o.data.vertices)
    hard = np.array([k in rigid for k in pv])
    W = {b.name: np.zeros(n) for b in arm.data.bones}
    if not hard.all():
        W = skin_weights(cfg, o, arm, names, pf, rigid)
        if cfg['rig'].get('shoulder_helpers', True):
            for s in 'lr':  # 上臂靠肩頭的一段分給過渡骨
                a, b = joint(cfg, 'shoulder', s), joint(cfg, 'elbow', s)
                co = np.array([v.co for v in o.data.vertices])
                t = np.clip(((co - a) @ (b - a)) / (b - a).length_squared, -.3, 1)
                up = W['upperarm_' + s].copy()
                k1, k2 = np.clip(1 - (t + .05) / .18, 0, 1), np.clip(1 - abs(t - .16) / .18, 0, 1)
                tot = np.maximum(k1 + k2, 1)
                W['shoulder_01_' + s], W['shoulder_02_' + s] = up * k1 / tot, up * k2 / tot
                W['upperarm_' + s] = up * (1 - (k1 + k2) / tot)
    for i, bone in rigid.items():
        m = pv == i
        for k in W:
            W[k][m] = 0
        W[bone][m] = 1
    W, lost = limit(W)
    if len(lost):
        sys.exit(f'RIG_FAILED {len(lost)} 個點沒有權重，例如 {[tuple(round(c, 3) for c in o.data.vertices[i].co) for i in lost[:5]]}；熱力權重失敗多半是網格有破口或自交，硬零件請列進 rigid')
    for k, w in W.items():
        arm.data.bones[k].use_deform = bool((w > 0).any())
        for j in np.where(w > 0)[0]:
            (o.vertex_groups.get(k) or o.vertex_groups.new(name=k)).add([int(j)], float(w[j]), 'REPLACE')
    o.modifiers.new('rig', 'ARMATURE').object = arm
    o.parent = arm
    return rigid


def split_weapon(cfg, o, arm):
    w = cfg['rig'].get('weapon')
    if not w:
        return None
    names, _, f = part_of_vertex(o)
    k = [i for i, n in enumerate(names) if any(fnmatch.fnmatch(n, p) for p in w['parts'])]
    if not k:
        sys.exit(f"RIG_FAILED weapon.parts {w['parts']} 找不到零件；現有零件：{names}")
    g = o.copy()
    g.data = o.data.copy()
    g.name = g.data.name = f"SM_{cfg['name']}_Weapon"
    bpy.context.scene.collection.objects.link(g)
    for x, want in ((g, True), (o, False)):
        bm = bmesh.new()
        bm.from_mesh(x.data)
        q = bm.faces.layers.int['part']
        bmesh.ops.delete(bm, geom=[y for y in bm.faces if (y[q] in k) != want], context='FACES')
        bm.to_mesh(x.data)
        bm.free()
    return g


def hold(arm, g, bone):
    if g:
        m = g.matrix_world.copy()
        g.parent, g.parent_type, g.parent_bone = arm, 'BONE', bone
        bpy.context.view_layer.update()
        g.matrix_world = m


# ── 姿勢 ──
def helpers(P, R):
    """由鎖骨與上臂的矩陣算出肩膀過渡骨。"""
    out = {}
    for s in 'lr':
        if HELP[0] + '_' + s not in R:
            continue
        c, u = 'clavicle_' + s, 'upperarm_' + s
        a, b = (P[c] @ R[c].inverted() @ R[u]).to_quaternion(), P[u].to_quaternion()
        if a.dot(b) < 0:
            b = -b
        for k, h in enumerate(HELP, 1):
            q = a.slerp(b, k / 3) @ R[u].to_quaternion().inverted()
            out[f'{h}_{s}'] = Matrix.LocRotScale(P[u].translation, q @ R[f'{h}_{s}'].to_quaternion(), None)
    return out


def reset(arm):
    arm.location = (0, 0, 0)
    for b in arm.pose.bones:
        b.matrix_basis.identity()
    bpy.context.view_layer.update()


def turn(arm, bone, axis, deg):
    """繞世界軸轉，從上層骨往下層骨呼叫。X 正＝往前彎、腿手往後擺；X 負＝抬腿抬手。"""
    bpy.context.view_layer.update()
    b = arm.pose.bones[bone]
    h = b.head.copy()
    b.matrix = Matrix.Translation(h) @ Matrix.Rotation(math.radians(deg), 4, axis) @ Matrix.Translation(-h) @ b.matrix


def geo(o):
    """變形後的頂點、面、面積。"""
    e = o.evaluated_get(bpy.context.evaluated_depsgraph_get())
    c = np.empty(len(e.data.vertices) * 3)
    e.data.vertices.foreach_get('co', c)
    w = np.array(e.matrix_world)
    return c.reshape(-1, 3) @ w[:3, :3].T + w[:3, 3], [tuple(p.vertices) for p in e.data.polygons], np.array([p.area for p in e.data.polygons])


GROUP = {'左臂': ('lowerarm_l', 'hand_l'), '右臂': ('lowerarm_r', 'hand_r'), '左腿': ('calf_l', 'foot_l', 'ball_l'), '右腿': ('calf_r', 'foot_r', 'ball_r'),
         '軀幹': ('pelvis', 'spine', 'thigh'), '頭': ('head', 'neck')}
PAIRS = (('左臂', '軀幹'), ('右臂', '軀幹'), ('左臂', '頭'), ('右臂', '頭'), ('左臂', '右臂'), ('左腿', '右腿'), ('左臂', '左腿'), ('右臂', '右腿'))


class Cross:
    """互相插進去的面數。和休息姿勢比，只看多出來的。"""

    def __init__(s, sk, weapon):
        s.sk, s.weapon = sk, weapon
        g = {x.index: x.name for x in sk.vertex_groups}
        main = [g[max(v.groups, key=lambda q: q.weight).group] for v in sk.data.vertices]
        s.mask = {k: [i for i, p in enumerate(sk.data.polygons) if all(main[j].startswith(pre) for j in p.vertices)] for k, pre in GROUP.items()}
        s.base = s.count()

    def count(s):
        c, F, _ = geo(s.sk)
        P = [V(q) for q in c]
        T = {k: BVHTree.FromPolygons(P, [F[i] for i in m]) for k, m in s.mask.items()}
        r = {f'{a}×{b}': len(T[a].overlap(T[b])) for a, b in PAIRS}
        if s.weapon:
            wc, wf, _ = geo(s.weapon)
            w = BVHTree.FromPolygons([V(q) for q in wc], wf)
            hand = {'l': '左臂', 'r': '右臂'}[s.weapon.parent_bone[-1]] if s.weapon.parent_bone else ''
            r.update({f'武器×{k}': len(w.overlap(T[k])) for k in GROUP if k != hand})
        return r

    def more(s):
        return {k: v - s.base[k] for k, v in s.count().items() if v > s.base[k]}


POSES = {
    'rest': [],
    'step': [('thigh_l', 'X', -32), ('calf_l', 'X', 18), ('thigh_r', 'X', 26), ('calf_r', 'X', 30), ('upperarm_l', 'X', 25), ('upperarm_r', 'X', -25), ('lowerarm_r', 'X', -25)],
    'arms_up': [('clavicle_l', 'Y', -12), ('upperarm_l', 'Y', -105), ('clavicle_r', 'Y', 12), ('upperarm_r', 'Y', 105)],
    'squat': [('thigh_l', 'X', -62), ('calf_l', 'X', 88), ('foot_l', 'X', -26), ('thigh_r', 'X', -62), ('calf_r', 'X', 88), ('foot_r', 'X', -26)],
    'twist': [('spine_01', 'X', 12), ('spine_02', 'Z', 16), ('spine_03', 'Z', 14), ('head', 'Z', 20)],
    'strike': [('spine_02', 'X', -6), ('spine_03', 'Z', -14), ('clavicle_r', 'Y', 14), ('upperarm_r', 'X', -125), ('lowerarm_r', 'X', -60), ('thigh_l', 'X', -18), ('calf_l', 'X', 14)],
}


def pose(arm, steps):
    reset(arm)
    for b, ax, d in steps:
        turn(arm, b, ax, d)
    bpy.context.view_layer.update()
    R = {b.name: b.matrix_local for b in arm.data.bones}
    for n, m in helpers({b.name: b.matrix.copy() for b in arm.pose.bones}, R).items():
        arm.pose.bones[n].matrix = m
    bpy.context.view_layer.update()


def islands(co, e, mask):
    p, ee = np.arange(len(co)), e[mask[e].all(1)]
    while len(ee):
        q = p.copy()
        np.minimum.at(q, ee[:, 0], p[ee[:, 1]])
        np.minimum.at(q, ee[:, 1], q[ee[:, 0]])
        q = q[q]
        if (q == p).all():
            break
        p = q
    return p


def glued(cfg, o):
    """四肢有沒有和身體黏成一塊：前臂、小腿中段的水平切片裡，肢體和身體中線不可相連。"""
    co, _, _ = geo(o)
    e = np.array([x.vertices[:] for x in o.data.edges])
    bad = []
    for a, b, name in (('elbow', 'wrist', '前臂'), ('knee', 'ankle', '小腿')):
        for s in 'lr':
            m = joint(cfg, a, s).lerp(joint(cfg, b, s), .5)
            band = abs(co[:, 2] - m.z) < cfg['height'] * .03
            p = islands(co, e, band)
            near = np.where(band & (np.hypot(co[:, 0] - m.x, co[:, 1] - m.y) < cfg['height'] * .06))[0]
            mine = set(p[near])
            if any(k in mine for k in p[np.where(band & (co[:, 0] * m.x < 0))[0]]):
                bad.append(name + ('左' if s == 'l' else '右'))
    return bad


def test(cfg, arm, sk, weapon, shots=True):
    bad = []
    g = glued(cfg, sk)
    if g:
        bad.append(f'四肢和身體黏在一起：{g}（在靜止姿勢把網格拆開，再綁）')
    n = [sum(1 for q in v.groups if q.weight > 0) for v in sk.data.vertices]
    s = [sum(q.weight for q in v.groups) for v in sk.data.vertices]
    print('RIG 骨數 %d，每點骨數 %d～%d，權重和 %.3f～%.3f' % (len(arm.data.bones), min(n), max(n), min(s), max(s)))
    X = Cross(sk, weapon)
    c0, _, a0 = geo(sk)
    names, owner, _ = part_of_vertex(sk)
    E = np.array([x.vertices[:] for x in sk.data.edges])
    L0 = np.linalg.norm(c0[E[:, 0]] - c0[E[:, 1]], axis=1)
    big = a0 > np.median(a0) * .2
    P = {**POSES, **{k: [tuple(q) for q in v] for k, v in cfg['rig'].get('poses', {}).items()}}
    if shots:
        C.stage_light()
        C.engine('eevee')
    for k, v in P.items():
        pose(arm, v)
        c, _, a = geo(sk)
        q = np.percentile((a / np.maximum(a0, 1e-12))[big], [1, 99])
        more = X.more()
        print('POSE %-8s 面積變化 %.2f～%.2f，多出來的穿插 %s' % (k, *q, more or '無'))
        L = np.linalg.norm(c[E[:, 0]] - c[E[:, 1]], axis=1)  # 整隻的百分位會蓋掉小零件，所以逐零件找拉長的邊
        torn = {}
        for i in np.where((L > L0 * 2.5) & (L - L0 > .07 * cfg['height']))[0]:
            torn[names[owner[E[i, 0]]]] = max(torn.get(names[owner[E[i, 0]]], 0), round(float(L[i] - L0[i]) * 1000))
        okay = cfg['rig'].get('stretch_ok', [])  # 看過姿勢圖、確定可以接受的布才列進來
        torn = {n: v for n, v in torn.items() if not any(fnmatch.fnmatch(n, p) for p in okay)}
        if torn:
            bad.append(f'{k}：被扯長（零件: mm）{torn}；硬的列 rigid，布類用 follow 指定跟哪些骨或加 extra_bones')
        if q[0] < .12 or q[1] > 4:
            bad.append(f'{k}：網格拉扯過頭 {q[0]:.2f}～{q[1]:.2f}')
        if shots:
            arm.location.z = -c[:, 2].min()
            bpy.context.view_layer.update()
            C.shoot(cfg, [x for x in ('front', 'q45', 'back') if x in cfg['views']], os.path.join('char', 'pose_' + k), 700)
    reset(arm)
    print('RIG_CHECK', '不通過' if bad else '通過', bad, '（穿插看圖決定：遊戲看不到的可以接受）')
    return bad


def main():
    a = C.args()
    cfg = load(a[0])
    for o in list(bpy.data.objects):
        if o.name != 'SM_' + cfg['name']:
            bpy.data.objects.remove(o)
    o = bpy.data.objects.get('SM_' + cfg['name']) or sys.exit('RIG_FAILED 找不到 SM_' + cfg['name'] + '，先跑 bake.py')
    o.hide_render = False
    arm = build_armature(cfg)
    g = split_weapon(cfg, o, arm)
    o.name = o.data.name = 'SK_' + cfg['name']
    weights(cfg, o, arm)
    if g:
        hold(arm, g, cfg['rig']['weapon']['bone'])
    bad = test(cfg, arm, o, g, '--no-shots' not in a)
    for x in [x for x in bpy.data.objects if x.type in ('LIGHT', 'CAMERA') or x.name == 'Ground']:
        bpy.data.objects.remove(x)
    bpy.ops.wm.save_as_mainfile(filepath=os.path.join(cfg['char'], cfg['name'] + '_rig.blend'))
    if bad:
        sys.exit(1)
    print('RIG_OK', flush=True)


if __name__ == '__main__':
    main()
