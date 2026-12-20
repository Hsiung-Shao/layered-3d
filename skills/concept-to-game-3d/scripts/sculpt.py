"""L3 雕刻：削石、崩角、裂紋、錘痕、木紋。階段腳本用 K.sculpt.<函式>。
重點：石頭的質感來自「平面切出的利稜」，不是雜訊。先用平面一刀刀削，再轉成密網格加敲鑿面。
低模沿用同一組切面（不做密網格），所以輪廓上的崩角在遊戲裡還在。"""
import math

import bmesh
import bpy
import numpy as np
from mathutils import Matrix, Vector
from mathutils.bvhtree import BVHTree

import kit as K

_tmp = None
CELLS = [(i, j, k) for i in (-1, 0, 1) for j in (-1, 0, 1) for k in (-1, 0, 1)]


# ── 雜訊 ──
def _hash(c, seed):
    x = (c[:, 0] * 73856093 ^ c[:, 1] * 19349663 ^ c[:, 2] * 83492791 ^ seed * 2654435761) & 0xffffffff
    x = (x ^ (x >> 15)) * 2246822519 & 0xffffffff
    x = (x ^ (x >> 13)) * 3266489917 & 0xffffffff
    return ((x ^ (x >> 16)) & 0xffffff) / 0x1000000


def noise(P, size, seed):
    """平滑雜訊，約 -1..1。"""
    Q = P / size
    C = np.floor(Q).astype(np.int64)
    f = Q - C
    f = f * f * (3 - 2 * f)
    out = 0
    for i in (0, 1):
        for j in (0, 1):
            for k in (0, 1):
                out = out + (_hash(C + (i, j, k), seed) * 2 - 1) * (f[:, 0] if i else 1 - f[:, 0]) * (f[:, 1] if j else 1 - f[:, 1]) * (f[:, 2] if k else 1 - f[:, 2])
    return out


def facet(P, size, seed, sharp=26.0):
    """敲鑿面：每格一片各自傾斜的平面，交界是利稜。約 -1..1。"""
    Q = P / size
    C = np.floor(Q).astype(np.int64)
    best, B = np.full(len(P), 9.0), []
    for k in CELLS:
        c = C + k
        q = Q - (c + np.stack([_hash(c, seed * 7 + n) for n in (1, 2, 3)], 1))
        d = (q * q).sum(1)
        best = np.minimum(best, d)
        B.append((d, (_hash(c, seed * 7 + 4) * 2 - 1) * .55 + sum((_hash(c, seed * 7 + 5 + i) * 2 - 1) * q[:, i] for i in range(3)) * 1.5))
    W = V = 0
    for d, v in B:
        w = np.exp(-sharp * (d - best))
        W, V = W + w, V + w * v
    return V / W


def dimple(P, size, seed):
    """錘窩：0 邊、1 窩底。"""
    Q = P / size
    C = np.floor(Q).astype(np.int64)
    best, r = np.full(len(P), 9.0), np.zeros(len(P))
    for k in CELLS:
        c = C + k
        d = ((Q - (c + .15 + .7 * np.stack([_hash(c, seed * 7 + n) for n in (1, 2, 3)], 1))) ** 2).sum(1)
        m = d < best
        best, r = np.where(m, d, best), np.where(m, _hash(c, seed * 7 + 4), r)
    return np.clip(1 - best / .75, 0, 1) * (.55 + .45 * r)


def smooth(a, b, x):
    t = np.clip((x - a) / (b - a), 0, 1)
    return t * t * (3 - 2 * t)


def segment_distance(P, S):
    d = np.full(len(P), 9.0)
    for a, b in S:
        ab = b - a
        t = np.clip(((P - a) @ ab) / max(ab @ ab, 1e-12), 0, 1)
        d = np.minimum(d, np.linalg.norm(P - (a + t[:, None] * ab), axis=1))
    return d


# ── 網格 ──
def apply(o):
    """修改器在只放這一件的小場景裡算，不必每件都更新整座模型。"""
    global _tmp
    if not _tmp or _tmp.name not in bpy.data.scenes:
        _tmp = bpy.data.scenes.new('SculptTmp')
    _tmp.collection.objects.link(o)
    v = _tmp.view_layers[0]
    v.update()
    me = bpy.data.meshes.new_from_object(o.evaluated_get(v.depsgraph), preserve_all_data_layers=True, depsgraph=v.depsgraph)
    o.modifiers.clear()
    o.data = me
    _tmp.collection.objects.unlink(o)


def get(o):
    n = len(o.data.vertices)
    P, V = np.empty(n * 3), np.empty(n * 3)
    o.data.vertices.foreach_get('co', P)
    o.data.vertex_normals.foreach_get('vector', V)
    return P.reshape(-1, 3), V.reshape(-1, 3).copy()


def put(o, P, edge=None):
    me = o.data
    me.vertices.foreach_set('co', P.ravel())
    me.polygons.foreach_set('use_smooth', [True] * len(me.polygons))
    if edge is not None:
        (me.attributes.get('edge') or me.attributes.new('edge', 'FLOAT', 'POINT')).data.foreach_set('value', np.minimum(edge, .05).astype(np.float32))
    me.update()


def sharp_edges(bm, angle):
    return [(np.array(e.verts[0].co), np.array(e.verts[1].co)) for e in bm.edges if len(e.link_faces) == 2 and e.calc_face_angle(0) > math.radians(angle)]


def dense(o, voxel):
    """轉成均勻密網格。回傳位置、抹平過的法線。"""
    m = o.modifiers.new('R', 'REMESH')
    m.mode, m.voxel_size = 'VOXEL', voxel
    apply(o)
    P, V = get(o)
    E = np.empty(len(o.data.edges) * 2, int)
    o.data.edges.foreach_get('vertices', E)
    a, b, n = E[::2], E[1::2], len(P)
    cnt = np.maximum(np.bincount(E, minlength=n), 1)[:, None]
    for _ in range(8):  # 法線抹平，推移時稜邊才不會炸開
        V = .5 * (V + np.stack([np.bincount(a, V[b, j], n) + np.bincount(b, V[a, j], n) for j in range(3)], 1) / cnt)
    return P, V / np.maximum(np.linalg.norm(V, axis=1), 1e-6)[:, None]


def scene_tree():
    v, f = [], []
    for o in K.COL.objects:
        if o['host'] == o['part']:
            b = len(v)
            v += [q.co.copy() for q in o.data.vertices]
            f += [tuple(i + b for i in p.vertices) for p in o.data.polygons]
    return BVHTree.FromPolygons(v, f)


def chisel(parts, hew=.005, chips=(0, 2), depth=(.003, .008), cell=.05, amp=.0028, every=.045, spall=.12, voxel=None, low_tris=160):
    """把石塊削成手工石。零件要是封閉的凸塊；有凹角的（L 形、階梯形）只會加石面起伏，請拆成幾塊凸的。
    hew     稜邊每刀最深（公尺）。10–20 公分的石塊用 .004–.008
    chips   每塊大崩角的數量範圍；depth 崩角深度
    cell    敲鑿面大小；amp 敲鑿面起伏
    every   稜邊平均多長一刀；spall 藏在石縫裡的邊偶爾大崩的機率"""
    parts = [o for o in parts if o]
    T = scene_tree()
    for o in parts:
        name = o['part']
        o.modifiers.clear()
        bm = bmesh.new()
        bm.from_mesh(o.data)
        bm.normal_update()
        vol = abs(K.volume(bm))
        size = sorted(max(v.co[i] for v in bm.verts) - min(v.co[i] for v in bm.verts) for i in range(3))
        c = sum((v.co for v in bm.verts), Vector()) / len(bm.verts)
        grow = min(hew * .5, size[0] * .04)  # 削完會瘦一圈，先放大補回來
        for v in bm.verts:
            v.co = c + (v.co - c) * (1 + grow / max(.02, size[1]))

        def cut(n, p):
            nonlocal bm
            k = bm.copy()
            bmesh.ops.bisect_plane(k, geom=k.verts[:] + k.edges[:] + k.faces[:], plane_co=p, plane_no=n, clear_outer=True)
            bmesh.ops.holes_fill(k, edges=[e for e in k.edges if len(e.link_faces) == 1], sides=0)
            if any(len(e.link_faces) != 2 for e in k.edges) or abs(K.volume(k)) < vol * .78:
                k.free()
                return
            bm.free()
            bm = k

        def seen(f):
            p = f.calc_center_median()
            return T.ray_cast(p + f.normal * .004, f.normal, .014)[0] is None
        faces = sorted(((f.calc_area(), f.normal.copy()) for f in bm.faces if seen(f)), key=lambda t: -t[0])
        if faces:
            o['face'] = tuple(faces[0][1])
        es = [e for e in bm.edges if len(e.link_faces) == 2 and e.calc_face_angle(0) > math.radians(28)]
        if all(e.is_convex for e in es):
            E = [(e.verts[0].co.copy(), e.verts[1].co.copy(), e.link_faces[0].normal.copy(), e.link_faces[1].normal.copy(), sum(seen(f) for f in e.link_faces)) for e in es if e.calc_length() > .012]
            r = K.rng(name + 'chip')
            out = Vector(o['face']) if 'face' in o else Vector((0, -1, 0))
            for _ in range(r.randint(*chips)):
                n = (out + Vector([r.uniform(-1, 1) for _ in 'xyz']) * .95).normalized()
                cut(n, max(bm.verts, key=lambda v: v.co.dot(n)).co - n * r.uniform(*depth))
            for i, (a, b, n1, n2, k) in enumerate(E):
                r = K.rng(f'{name}e{i}')  # 每條邊自己的亂數，高低模的刀才會一樣
                if not k:
                    continue
                L = (b - a).length
                d = (b - a) / L
                dp = hew if k == 2 or r.random() < spall else min(hew * .32, .0024)  # 轉角削深、石縫邊輕削
                for _ in range(max(1, min(9 if k == 2 else 4, round(L / every + r.uniform(-.4, .6))))):
                    n = (n1.lerp(n2, r.uniform(.22, .78)).normalized() + d * r.uniform(-1, 1) * min(.16, dp * 1.1 / L)).normalized()
                    cut(n, a.lerp(b, r.uniform(.1, .9)) - n * dp * (.12 + .88 * r.random() ** 2.2))
            for i, (area, n0) in enumerate(faces):
                if area > .003:
                    r = K.rng(f'{name}f{i}')
                    for _ in range(2):  # 石面本身也不是完全平
                        n = (n0 + Vector([r.uniform(-.06, .06) for _ in 'xyz'])).normalized()
                        cut(n, max(bm.verts, key=lambda v: v.co.dot(n)).co - n * hew * r.uniform(.2, .42))
        else:
            print('NOTE', name, '有凹角，只加石面起伏，不削稜；要崩角請拆成凸塊')
        if K.LOW:
            bmesh.ops.remove_doubles(bm, verts=bm.verts, dist=.0012)
            bmesh.ops.dissolve_degenerate(bm, edges=bm.edges, dist=1e-5)
            bmesh.ops.triangulate(bm, faces=bm.faces[:])
            if -.02 < min(v.co.z for v in bm.verts) < .003:  # 貼地的件不准低於地面
                for v in bm.verts:
                    v.co.z = max(v.co.z, 0)
            n = len(bm.faces)
            bm.to_mesh(o.data)
            bm.free()
            if n > low_tris:
                m = o.modifiers.new('D', 'DECIMATE')
                m.ratio, m.use_collapse_triangulate = low_tris / n, True
                apply(o)
            continue
        S = sharp_edges(bm, 22)
        bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
        bm.to_mesh(o.data)
        bm.free()
        P, V = dense(o, voxel or min(.004, max(.0016, size[2] / 110)))
        sd = K.rng(name + 'n').randrange(1 << 20)
        ed = segment_distance(P, S)
        h = amp * (.5 + .5 * facet(P, cell, sd)) + amp * .45 * np.maximum(0, facet(P, cell * .45, sd + 3))
        h += amp * 1.6 * smooth(.36, .50, noise(P, .024, sd + 8)) * (1 - smooth(.004, .012, ed)) + .00018 * noise(P, .006, sd + 9)
        low = P[:, 2].min()
        P = P - V * h[:, None]
        if low < .003:
            P[:, 2] = np.maximum(P[:, 2], 0)
        put(o, P, ed)
    return parts


def crack(parts, share=.3, length=(.035, .08), width=.0013, depth=.0036, seed=1):
    """挑一部分石塊刻裂紋：從石塊外緣走折線進來，帶一條岔線，尾端收淡。要在 chisel 之後。"""
    parts = [o for o in parts if o]
    if K.LOW:
        return
    R = K.rng(f'crack{seed}')
    for o in R.sample(parts, round(len(parts) * share)):
        r = K.rng(o['part'] + 'crack')
        P, V = get(o)
        out = np.array(o.get('face', (0, -1, 0)), float)
        F = P[V @ out > .6]
        if len(F) < 50:
            continue
        t1 = np.cross(out, (0, 0, 1) if abs(out[2]) < .9 else (1, 0, 0))
        t1 /= np.linalg.norm(t1)
        t2, a, L, S = np.cross(out, t1), r.uniform(0, K.TAU), r.uniform(*length), []
        d = t1 * math.cos(a) + t2 * math.sin(a)

        def walk(p, d, L, n):
            pts = [p]
            for _ in range(n):
                k = r.uniform(-.55, .55)
                q = p + (d * math.cos(k) + np.cross(out, d) * math.sin(k)) * L / n
                q = F[np.argmin(((F - q) ** 2).sum(1))]
                S.append((p, q))
                pts.append(q)
                p = q
            return pts
        w = walk(F[np.argmin(F @ d)], d, L, 5)
        walk(w[3], d * .7 + np.cross(out, d) * .7 * r.choice((-1, 1)), L * .4, 3)
        g = segment_distance(P, S)
        fade = np.clip(1.15 - np.linalg.norm(P - S[0][0], axis=1) / (L * 1.05), .25, 1)
        put(o, P - V * (depth * fade * np.exp(-(g / (width * fade)) ** 2))[:, None])


def _surface(parts, voxel, push):
    if K.LOW:
        return
    for o in parts:
        if not o:
            continue
        bm = bmesh.new()
        bm.from_mesh(o.data)
        S = sharp_edges(bm, 35)
        bm.free()
        apply(o)
        size = max(max(v.co[i] for v in o.data.vertices) - min(v.co[i] for v in o.data.vertices) for i in range(3))
        thin = min(max(v.co[i] for v in o.data.vertices) - min(v.co[i] for v in o.data.vertices) for i in range(3))
        P, V = dense(o, min(voxel or max(.0012, size / 220), thin / 5))
        put(o, P - V * push(P, K.rng(o['part'] + 's').randrange(1 << 20))[:, None], segment_distance(P, S) if 0 < len(S) < 600 else np.full(len(P), .05))


def hammer(parts, cell=.011, amp=.0008, warp=.0006, voxel=None):
    """鐵、銅、銀的錘痕。"""
    _surface(parts, voxel, lambda P, s: amp * dimple(P, cell, s) + warp * noise(P, .03, s + 9))


def grain(parts, axis=(0, 0, 1), amp=1.0, split=.5, voxel=None):
    """木紋與順紋裂縫。axis 是木頭的長軸方向。"""
    ax = np.array(Vector(axis).normalized())

    def push(P, s):
        Q = P - (P @ ax)[:, None] * ax * .94  # 沿長軸壓縮＝紋路拉長
        Q = Q + noise(P, .05, s)[:, None] * .0022 * np.cross(ax, (.3, .5, .81))
        g, f = np.maximum(0, noise(Q, .0050, s + 100)), np.maximum(0, noise(Q, .0025, s + 200))
        k = np.exp(-((noise(Q, .0125, s + 300) - .12) / .05) ** 2) * smooth(split, split + .22, noise(P, .06, s + 400) * .5 + .5)
        return amp * (.0019 * g ** .8 + .0010 * f + .0034 * k + .0006 * (noise(P, .022, s + 500) * .5 + .5))
    _surface(parts, voxel, push)
