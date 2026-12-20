"""高模 → 低模、UV、貼圖、匯出。
blender -b --factory-startup --python-exit-code 1 -P bake.py -- <模型資料夾> [--low-only] [--res 512]
  --low-only 只做低模和檢查，不烘（先跑這個，過了再烘）
  --res      低解析度試烘，不超取樣
輸出 out/game/：SM_<名字>.fbx／.glb、T_<名字>_BC／N_GL／N_DX／ORM／E.png、<名字>_game.blend、bake.json。
做法：每件零件和它的高模一起挪到空地再烘，鄰居不會互相印上去；AO 則放回原位烘，保留接觸陰影。"""
import json
import math
import os
import random
import sys
import time

import bmesh
import bpy
import numpy as np
from mathutils import Vector

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import common as C  # noqa: E402
import mesh_check  # noqa: E402

E = bpy.ops


def ground():
    me = bpy.data.meshes.new('g')
    me.from_pydata([(-9, -9, -.001), (9, -9, -.001), (9, 9, -.001), (-9, 9, -.001)], [], [(0, 1, 2, 3)])
    return bpy.data.objects.new('g', me)


def cull(parts):
    """刪掉從外面任何方向都看不到的面。取樣點要靠近邊緣，否則只露一角的面會被誤刪。"""
    T, _ = mesh_check.tree(parts + [ground()])
    r = random.Random(3)
    D = [Vector([r.gauss(0, 1) for _ in range(3)]).normalized() for _ in range(96)]
    gone = total = 0
    step = max(o.dimensions.length for o in parts) / 60
    for o in list(parts):
        bm = bmesh.new()
        bm.from_mesh(o.data)
        dead = []
        for f in bm.faces:
            c, V = f.calc_center_median(), [v.co for v in f.verts]
            P = [c] + [c.lerp(v, k) for v in V for k in (.5, .97)] + [c.lerp((a + b) / 2, .97) for a, b in zip(V, V[1:] + V[:1])]
            n = min(12, int(max((a - b).length for a, b in zip(V, V[1:] + V[:1])) / step))  # 大面可能只從一條窄縫露出來，取樣要夠密
            if n > 1:
                P += [c + (a - c) * (i / n * .98) + (b - c) * (j / n * .98) for a, b in zip(V, V[1:] + V[:1]) for i in range(n + 1) for j in range(n + 1 - i)]
            if not any(T.ray_cast(p + f.normal * 5e-4, d, 50)[0] is None for d in D if d.dot(f.normal) > .03 for p in P):
                dead.append(f)
        total += len(bm.faces)
        gone += len(dead)
        bmesh.ops.delete(bm, geom=dead, context='FACES')
        bm.to_mesh(o.data)
        empty = not bm.faces
        bm.free()
        if empty:
            parts.remove(o)
            bpy.data.objects.remove(o)
    print(f'LOW 刪掉看不到的面 {gone}/{total}')
    return parts


def select(objs, active=None):
    E.object.select_all(action='DESELECT')
    for o in objs:
        o.select_set(True)
    bpy.context.view_layer.objects.active = active or objs[0]


def join(objs, name):
    select(objs)
    if len(objs) > 1:
        E.object.join()
    o = bpy.context.view_layer.objects.active
    o.name = o.data.name = name
    return o


def unwrap(parts, pad):
    """先逐件攤平，統一密度，再照 density 放大縮小，最後一起排。"""
    for o in parts:
        o.data.uv_layers.new(name='UV')
        select([o])
        E.object.mode_set(mode='EDIT')
        E.mesh.select_all(action='SELECT')
        E.uv.smart_project(angle_limit=math.radians(55), island_margin=0)
        E.object.mode_set(mode='OBJECT')
        me = o.data
        area = sum(p.area for p in me.polygons)
        uv = np.empty(len(me.loops) * 2, np.float32)
        me.uv_layers[0].data.foreach_get('uv', uv)
        uv = uv.reshape(-1, 2)
        flat = 0
        for p in me.polygons:
            q = uv[list(p.loop_indices)]
            flat += abs(np.dot(q[:, 0], np.roll(q[:, 1], 1)) - np.dot(q[:, 1], np.roll(q[:, 0], 1))) / 2
        uv *= math.sqrt(area / max(flat, 1e-12)) * o['density']
        me.uv_layers[0].data.foreach_set('uv', uv.ravel())
    low = join(parts, 'SM')
    select([low])
    E.object.mode_set(mode='EDIT')
    E.mesh.select_all(action='SELECT')
    E.uv.select_all(action='SELECT')
    E.uv.pack_islands(rotate=True, scale=True, margin_method='FRACTION', margin=pad, shape_method='CONCAVE')
    E.object.mode_set(mode='OBJECT')
    return low


def uv_check(low):
    """展開法偶爾會把整片縮成一條線，重疊檢查看不出來，所以逐面量密度。"""
    me = low.data
    uv = np.empty(len(me.loops) * 2, np.float32)
    me.uv_layers[0].data.foreach_get('uv', uv)
    uv = uv.reshape(-1, 3, 2)  # 已全部三角化
    e1, e2 = uv[:, 1] - uv[:, 0], uv[:, 2] - uv[:, 0]
    a = np.abs(e1[:, 0] * e2[:, 1] - e1[:, 1] * e2[:, 0]) / 2
    s = np.array([p.area for p in me.polygons])
    big = s > 1e-6
    d = np.sqrt(a[big] / s[big])
    squashed = int((d < np.median(d) * .12).sum())
    print('UV 範圍 %.3f～%.3f，使用率 %.0f%%，被壓扁的面 %d／%d' % (uv.min(), uv.max(), a.sum() * 100, squashed, len(d)))
    return uv.min() > -1e-4 and uv.max() < 1.0001 and squashed <= len(d) * .01


class Baker:
    def __init__(s, low, high, size, reach):
        s.low, s.high, s.n, s.reach = low, high, size, reach
        s.mat = bpy.data.materials.new('BakeTarget')
        s.mat.use_nodes = True
        s.node = s.mat.node_tree.nodes.new('ShaderNodeTexImage')
        s.mat.node_tree.nodes.active = s.node
        low.data.materials.clear()
        low.data.materials.append(s.mat)
        low.data.polygons.foreach_set('material_index', [0] * len(low.data.polygons))

    def run(s, kind, samples, self_=False):
        i = bpy.data.images.new('bake', s.n, s.n, alpha=True, float_buffer=True, is_data=True)
        s.node.image = i
        cy = bpy.context.scene.cycles
        cy.samples, cy.use_denoising = samples, False
        select([s.low] if self_ else [s.high, s.low], s.low)
        s.high.hide_render = self_
        k = {} if self_ else dict(use_selected_to_active=True, use_cage=True, cage_extrusion=s.reach, max_ray_distance=s.reach * 2.5)
        if kind == 'NORMAL':
            k['normal_space'] = 'TANGENT'
        t = time.time()
        E.object.bake(type=kind, margin=0, use_clear=True, **k)
        p = np.empty(s.n * s.n * 4, np.float32)
        i.pixels.foreach_get(p)
        bpy.data.images.remove(i)
        print(f'BAKE {kind} {time.time() - t:.0f}s', flush=True)
        return p.reshape(s.n, s.n, 4)[..., :3].copy()

    def part_ids(s):
        """烘低模自己的零件編號：知道哪些像素有貼到東西、屬於哪一件。"""
        t = s.mat.node_tree
        out = next(n for n in t.nodes if n.type == 'OUTPUT_MATERIAL')
        em, at, add = t.nodes.new('ShaderNodeEmission'), t.nodes.new('ShaderNodeAttribute'), t.nodes.new('ShaderNodeMath')
        at.attribute_name = 'part_id'
        add.inputs[1].default_value = 1
        t.links.new(at.outputs['Fac'], add.inputs[0])
        t.links.new(add.outputs[0], em.inputs[0])
        t.links.new(em.outputs[0], out.inputs[0])
        t.nodes.active = s.node
        return np.rint(s.run('EMIT', 1, self_=True)[..., 0]).astype(int) - 1


def emit(mats, what):
    """把材質的某個輸入改接到發光，烘 EMIT 就能拿到沒有光影的數值。回傳復原用的函式。"""
    undo = []
    for m in mats:
        t = m.node_tree
        out = next(n for n in t.nodes if n.type == 'OUTPUT_MATERIAL' and n.is_active_output)
        old = out.inputs[0].links[0].from_socket
        b = next(n for n in t.nodes if n.type == 'BSDF_PRINCIPLED')
        e = t.nodes.new('ShaderNodeEmission')
        if what == 'hit':
            e.inputs[0].default_value = (1, 1, 1, 1)
        else:
            src = b.inputs[what]
            if src.links:
                t.links.new(src.links[0].from_socket, e.inputs[0])
            else:
                v = src.default_value
                e.inputs[0].default_value = tuple(v) if hasattr(v, '__len__') else (v, v, v, 1)
            if what == 'Emission Color':
                q = b.inputs['Emission Strength']
                if q.links:
                    t.links.new(q.links[0].from_socket, e.inputs[1])
                else:
                    e.inputs[1].default_value = q.default_value
        t.links.new(e.outputs[0], out.inputs[0])
        undo.append((t, e, old, out))

    def back():
        for t, e, old, out in undo:
            t.links.new(old, out.inputs[0])
            t.nodes.remove(e)
    return back


def fill(img, ok, steps):
    """沒有資料的像素從旁邊補，同時當作貼圖留邊。"""
    img, ok = img.copy(), ok.copy()
    for _ in range(steps):
        if ok.all():
            break
        s, n = np.zeros_like(img), np.zeros(ok.shape, np.float32)
        for ax, d in ((0, 1), (0, -1), (1, 1), (1, -1)):
            k = np.roll(ok, d, ax)
            s += np.roll(img, d, ax) * k[..., None]
            n += k
        new = ~ok & (n > 0)
        img[new] = s[new] / n[new][:, None]
        ok |= new
    return img, ok


def shrink(img, ok, ss):
    """超取樣縮圖：只平均有效像素。"""
    n = img.shape[0] // ss
    w = ok.astype(np.float32).reshape(n, ss, n, ss).sum((1, 3))
    a = (img * ok[..., None]).reshape(n, ss, n, ss, 3).sum((1, 3))
    return a / np.maximum(w, 1)[..., None], w > 0


def srgb(x):
    x = np.clip(x, 0, 1)
    return np.where(x <= .0031308, x * 12.92, 1.055 * x ** (1 / 2.4) - .055)


def save(path, a):
    n = a.shape[0]
    i = bpy.data.images.new('out', n, n, alpha=False, is_data=True)
    i.pixels.foreach_set(np.dstack([np.clip(a, 0, 1), np.ones((n, n))]).astype(np.float32).ravel())
    i.filepath_raw, i.file_format = path, 'PNG'
    i.save()
    bpy.data.images.remove(i)


def game_material(name, d, strength):
    """遊戲用材質：貼圖接回 Principled，用來驗收烘焙結果，也是 GLB 匯出的材質。"""
    m = bpy.data.materials.new('M_' + name)
    m.use_nodes = True
    t = m.node_tree
    b = next(n for n in t.nodes if n.type == 'BSDF_PRINCIPLED')

    def tex(k, data):
        n = t.nodes.new('ShaderNodeTexImage')
        n.image = bpy.data.images.load(os.path.join(d, f'T_{name}_{k}.png'))
        n.image.colorspace_settings.name = 'Non-Color' if data else 'sRGB'
        return n.outputs[0]
    t.links.new(tex('BC', False), b.inputs['Base Color'])
    s = t.nodes.new('ShaderNodeSeparateColor')
    t.links.new(tex('ORM', True), s.inputs[0])
    t.links.new(s.outputs[1], b.inputs['Roughness'])
    t.links.new(s.outputs[2], b.inputs['Metallic'])
    n = t.nodes.new('ShaderNodeNormalMap')
    t.links.new(tex('N_GL', True), n.inputs['Color'])
    t.links.new(n.outputs[0], b.inputs['Normal'])
    t.links.new(tex('E', False), b.inputs['Emission Color'])
    b.inputs['Emission Strength'].default_value = strength
    return m


def arrange(objs, apart):
    """apart=1 每件分開擺，0 放回原位。"""
    for o in objs:
        n = len(o.data.vertices)
        p, q = np.empty(n * 3, np.float32), np.empty(n * 3, np.float32)
        if 'home' not in o.data.attributes:
            o.data.vertices.foreach_get('co', p)
            o.data.attributes.new('home', 'FLOAT_VECTOR', 'POINT').data.foreach_set('vector', p)
        o.data.attributes['home'].data.foreach_get('vector', p)
        o.data.attributes['off'].data.foreach_get('vector', q)
        o.data.vertices.foreach_set('co', p + q * apart)
        o.data.update()


def export(L, name, d, tris):
    select([L])
    fbx = os.path.join(d, f'SM_{name}.fbx')
    E.export_scene.fbx(filepath=fbx, use_selection=True, object_types={'MESH'}, mesh_smooth_type='FACE', use_tspace=True, add_leaf_bones=False)
    E.export_scene.gltf(filepath=os.path.join(d, f'SM_{name}.glb'), use_selection=True, export_format='GLB')
    old = set(bpy.data.objects)
    E.import_scene.fbx(filepath=fbx)  # 讀回來量，確認面數和大小沒變
    r = next(o for o in bpy.data.objects if o not in old)
    bpy.context.view_layer.update()
    box = lambda o: [f((o.matrix_world @ v.co)[i] for v in o.data.vertices) for i in range(3) for f in (min, max)]
    gap = max(abs(p - q) for p, q in zip(box(r), box(L)))
    same = sum(len(p.vertices) - 2 for p in r.data.polygons) == tris
    print('FBX 讀回 外框最大差 %.5f，面數相同 %s' % (gap, same))
    bpy.data.objects.remove(r)
    return bool(gap < .001 and same)


def make_low(cfg):
    low = C.run_stages(cfg, cfg['stages'][-1], True)
    if mesh_check.check(cfg, low, True):
        sys.exit('LOW_FAILED 低模沒過檢查，先修再烘')
    if cfg.get('cull', True):
        low = cull(low)  # 角色要在 model.json 設 cull:false：動起來會露出原本藏住的面
    for o in low:
        bm = bmesh.new()
        bm.from_mesh(o.data)
        bmesh.ops.triangulate(bm, faces=bm.faces[:])  # 烘焙和引擎要用同一種切法，法線才對得上
        bm.to_mesh(o.data)
        bm.free()
    if mesh_check.check(cfg, low, True, culled=cfg.get('cull', True)):
        sys.exit('LOW_FAILED 刪隱藏面後出現破洞')
    return low


def main():
    a = C.args()
    cfg = C.load(a[0])
    name = cfg['name']
    res = int(a[a.index('--res') + 1]) if '--res' in a else cfg.get('texture', 2048)
    ss = 1 if '--res' in a else cfg.get('supersample', 2)
    for o in list(bpy.data.objects):
        bpy.data.objects.remove(o)
    low = make_low(cfg)
    if '--low-only' in a:
        bpy.ops.wm.save_as_mainfile(filepath=os.path.join(cfg['out'], 'low.blend'))
        print('LOW_OK', flush=True)
        return

    names = [o['part'] for o in low]
    high = C.run_stages(cfg, cfg['stages'][-1], False)
    if mesh_check.check(cfg, high, False):
        sys.exit('HIGH_FAILED 高模沒過檢查')
    lost = sorted({o['host'] for o in high} - set(names))
    if lost:
        print('NOTE 這些高模零件沒有對應的低模（完全藏住，或 host 名字打錯）：', lost[:10])
    high = [o for o in high if o['host'] in names]
    size = max(cfg['height'], cfg.get('width', 0)) * 1.6
    side = math.ceil(math.sqrt(len(names)))
    off = {n: np.array([(i % side + 1) * size, (i // side + 1) * size, 0], np.float32) for i, n in enumerate(names)}
    for objs, key in ((low, 'part'), (high, 'host')):
        for o in objs:
            o.data.attributes.new('off', 'FLOAT_VECTOR', 'POINT').data.foreach_set('vector', np.tile(off[o[key]], len(o.data.vertices)))
    for i, o in enumerate(low):
        o.data.attributes.new('part_id', 'FLOAT', 'FACE').data.foreach_set('value', [float(i)] * len(o.data.polygons))
        o.data.attributes.new('part', 'INT', 'FACE').data.foreach_set('value', [i] * len(o.data.polygons))  # 綁骨架時靠它認零件
    tris = sum(len(o.data.polygons) for o in low)
    pad = max(2.5, res / 400) / res
    L = unwrap(low, pad)
    if not uv_check(L):
        sys.exit('UV_FAILED')
    Hi = join(high, 'HighJoined')  # 高模併成一件，烘焙快很多
    L.data.shade_smooth()
    L.data.set_sharp_from_angle(angle=math.radians(cfg.get('hard_angle', 50)))
    mats = [m for m in Hi.data.materials if m]

    C.engine('cycles')
    B = Baker(L, Hi, res * ss, cfg.get('bake_reach', .015))
    arrange((L, Hi), 1)
    pid = B.part_ids()
    back = emit(mats, 'hit')
    hit = B.run('EMIT', 1)[..., 0] > .5
    back()
    cover = pid >= 0
    miss, ok = cover & ~hit, cover & hit
    worst = sorted(((float(miss[pid == i].mean()), n) for i, n in enumerate(names) if (pid == i).any()), reverse=True)
    pct = float(100 * miss.sum() / cover.sum())
    print('MISS 打不到高模的像素 %.2f%%；最嚴重' % pct, [(n, '%.0f%%' % (v * 100)) for v, n in worst[:8] if v > .02])
    M = {}
    for k, what, s in (('BC', 'Base Color', 16), ('R', 'Roughness', 4), ('M', 'Metallic', 4), ('E', 'Emission Color', 4)):
        back = emit(mats, what)
        M[k] = B.run('EMIT', s)
        back()
    nrm = B.run('NORMAL', 8)
    arrange((L, Hi), 0)
    ao = B.run('AO', 32)

    steps = int(pad * res) + 6
    d = os.path.join(cfg['out'], 'game')
    os.makedirs(d, exist_ok=True)

    def done(x):
        return fill(*shrink(x, ok, ss), steps)[0]
    peak = max(1.0, float(np.percentile(M['E'][ok].max(-1), 99.9)))  # 發光超過 1 的部分另存倍數
    side = ok & (nrm[..., 2] < .58)  # 射線打到縫裡的側面或背面，法線朝內，打光會變黑點：不用，從旁邊補
    print('NORMAL 朝內改用旁邊補的像素 %.2f%%' % (100 * side.sum() / cover.sum()))
    nv, has = fill(*shrink(nrm, ok & ~side, ss), steps)
    nv = nv * 2 - 1
    nv /= np.maximum(np.linalg.norm(nv, axis=-1, keepdims=True), 1e-6)
    nv[~has] = (0, 0, 1)
    gl = nv * .5 + .5
    dx = gl.copy()
    dx[..., 1] = 1 - dx[..., 1]
    P = lambda k: os.path.join(d, f'T_{name}_{k}.png')
    save(P('BC'), srgb(done(M['BC'])))
    save(P('E'), srgb(done(M['E'] / peak)))
    save(P('N_GL'), gl)
    save(P('N_DX'), dx)
    save(P('ORM'), np.dstack([fill(*shrink(ao, ok & ~(side & (ao[..., 0] < .05)), ss), steps)[0][..., 0], done(M['R'])[..., 0], done(M['M'])[..., 0]]))

    L.data.materials.clear()
    L.data.materials.append(game_material(name, d, peak))
    for k in ('off', 'home', 'part_id', 'pos', 'rnd'):
        if k in L.data.attributes:
            L.data.attributes.remove(L.data.attributes[k])
    L.name = L.data.name = 'SM_' + name
    for k in ('part', 'host', 'density'):
        if k in L:
            del L[k]
    L['parts'] = json.dumps(names, ensure_ascii=False)
    good = export(L, name, d, tris)
    info = dict(name=name, triangles=tris, texture=res, emission_strength=round(peak, 3), miss_percent=round(pct, 2), miss_parts={n: round(v, 3) for v, n in worst if v > .02}, fbx_ok=good)
    with open(os.path.join(d, 'bake.json'), 'w', encoding='utf8') as f:
        json.dump(info, f, ensure_ascii=False, indent=1)
    bpy.ops.wm.save_as_mainfile(filepath=os.path.join(d, f'{name}_game.blend'))
    print('BAKE_OK' if good else 'BAKE_FAILED', info, flush=True)
    if not good:
        sys.exit(1)


if __name__ == '__main__':
    main()
