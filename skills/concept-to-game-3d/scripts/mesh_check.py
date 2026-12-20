"""幾何檢查：面朝反、非流形、零面積、懸空、尺寸、面數；低模另外查看穿（破洞）。build.py 與 bake.py 會自動呼叫。"""
import math
from collections import Counter

import bmesh
import bpy
from mathutils import Vector
from mathutils.bvhtree import BVHTree

from kit import volume


def tree(parts):
    v, f, own = [], [], []
    for o in parts:
        b = len(v)
        v += [p.co.copy() for p in o.data.vertices]
        for p in o.data.polygons:
            f.append(tuple(i + b for i in p.vertices))
            own.append(o['part'] if 'part' in o else o.name)
    return BVHTree.FromPolygons(v, f), own


def floating(parts, reach):
    """從碰到地面的零件往外連，連不到的就是懸空。"""
    T = {o: BVHTree.FromPolygons([v.co for v in o.data.vertices], [tuple(p.vertices) for p in o.data.polygons], epsilon=reach / 2) for o in parts}
    B = {o: ([min(v.co[i] for v in o.data.vertices) - reach for i in range(3)], [max(v.co[i] for v in o.data.vertices) + reach for i in range(3)]) for o in parts}
    seen = [o for o in parts if B[o][0][2] + reach < .006]
    rest = set(parts) - set(seen)
    while seen:
        a = seen.pop()
        for b in list(rest):
            if all(B[a][0][i] <= B[b][1][i] and B[b][0][i] <= B[a][1][i] for i in range(3)) and T[a].overlap(T[b]):
                rest.discard(b)
                seen.append(b)
    return sorted(o['part'] for o in rest)


def see_through(parts, cfg):
    """從外面打平行光線，先碰到背面就是破洞。"""
    T, own = tree(parts)
    H, W = cfg['height'], cfg.get('width', cfg['height'])
    hit, bad, where = 0, Counter(), {}
    n = 60
    for el in (8, 35, 62):
        for az in range(0, 360, 30):
            a, e = math.radians(az), math.radians(el)
            d = Vector((math.sin(a) * math.cos(e), -math.cos(a) * math.cos(e), math.sin(e)))
            x = d.cross(Vector((0, 0, 1))).normalized()
            y = x.cross(d)
            R = max(H, W) * .75
            for i in range(-n, n + 1):
                for j in range(-n, n + 1):
                    h = T.ray_cast(Vector((0, 0, H / 2)) + (x * i + y * j) * (R / n) + d * 4 * R, -d)
                    if h[0] and h[0].z > .002:
                        hit += 1
                        if h[1].dot(d) < -.05:
                            bad[own[h[2]]] += 1
                            where.setdefault(own[h[2]], (az, el, [round(q, 3) for q in h[0]]))
    return hit, bad, where


def check(cfg, parts, low, culled=False):
    bad = []

    def fail(*x):
        print('FAIL', *x)
        bad.append(x)

    tris = sum(len(p.vertices) - 2 for o in parts for p in o.data.polygons)
    lo = [min(v.co[i] for o in parts for v in o.data.vertices) for i in range(3)]
    hi = [max(v.co[i] for o in parts for v in o.data.vertices) for i in range(3)]
    print(f"CHECK 零件 {len(parts)}，三角面 {tris}，外框 寬 {hi[0] - lo[0]:.3f} 深 {hi[1] - lo[1]:.3f} 高 {hi[2] - lo[2]:.3f}，最低 {lo[2]:.4f}")
    if abs(lo[2]) > .005:
        fail('底部不在 Z=0：', round(lo[2], 4))
    if abs(hi[2] - cfg['height']) > cfg['height'] * .03:
        fail('高度和設定差超過 3%：', round(hi[2], 3), '設定', cfg['height'])
    if low and tris > cfg['budget']:
        fail('低模超出面數預算：', tris, '>', cfg['budget'])
    if not culled:
        for o in parts:
            bm = bmesh.new()
            bm.from_mesh(o.data)
            many = sum(len(e.link_faces) > 2 for e in bm.edges)
            op = sum(len(e.link_faces) == 1 for e in bm.edges)
            zero = sum(f.calc_area() < 1e-10 for f in bm.faces)
            if many:
                fail(o['part'], '有', many, '條邊被三個以上的面共用')
            if not op and volume(bm) <= 0:
                fail(o['part'], '面朝內，會烘成全黑、在引擎裡透明')
            if op and not o.get('open_ok'):
                fail(o['part'], '有', op, "條開口邊；確定看不到背面才設 o['open_ok']=True")
            if zero > len(bm.faces) * .01:
                print('NOTE', o['part'], '零面積面', zero)
            bm.free()
        f = floating(parts, .004)
        ok = set(cfg.get('floating_ok', []))
        f = [n for n in f if not any(n.startswith(k) for k in ok)]
        if f:
            fail('懸空零件（浮空造型請列進 floating_ok）：', f[:12])
    if low:
        h, b, w = see_through(parts, cfg)
        s = sum(b.values())
        print(f'CHECK 看穿：打中 {h}，看到背面 {s}')
        if s > h * .0003:
            for k, c in b.most_common(6):
                fail('破洞', k, c, '條光線；方位、仰角、位置', w[k])
    print('CHECK', '不通過 %d 項' % len(bad) if bad else '通過')
    return bad
