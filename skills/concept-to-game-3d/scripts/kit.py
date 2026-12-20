"""分層建模工具。階段腳本（l1.py、l2.py…）執行時可直接用 K.<函式>。
同一份階段腳本會跑兩次：高模（LOW=False）和低模（LOW=True）。低模用同一組尺寸、較少分段重建，不靠自動減面。
單位公尺，Z 朝上，正面朝 -Y，原點在底部中心。"""
import math
import random
import zlib

import bmesh
import bpy
import numpy as np
from mathutils import Euler, Matrix, Vector

LOW = False
COL = None
CUT = None
TAU = 2 * math.pi


def begin(low):
    """開一個新的集合，之後建的零件都放進去。"""
    global LOW, COL, CUT
    LOW = low
    COL = bpy.data.collections.new('Low' if low else 'High')
    CUT = bpy.data.collections.new('Cutters')
    for c in (COL, CUT):
        bpy.context.scene.collection.children.link(c)
    CUT.hide_render = True


def lod(high, low):
    return low if LOW else high


def rng(name):
    """照名字給固定的亂數，高低模才會一致。"""
    return random.Random(zlib.crc32(name.encode()))


def material(name):
    m = bpy.data.materials.get(name)
    if not m:
        m = bpy.data.materials.new(name)
        m.use_nodes = True
    return m


def volume(bm):
    return sum(f.verts[0].co.dot((f.verts[i].co).cross(f.verts[i + 1].co)) for f in bm.faces for i in range(1, len(f.verts) - 1)) / 6


def obj(name, bm, mat, host=None, density=1.0, smooth=False, matrix=None):
    """登記一個零件。
    host：這件只存在高模，細節烘到名叫 host 的低模零件上（鉚釘、貼面石塊、小裂片）。
    density：貼圖密度倍數，刻字或臉部調高，看不清楚的內襯調低。"""
    if LOW and host:
        bm.free()
        return None
    if matrix:
        bm.transform(matrix)
    if all(e.is_manifold for e in bm.edges) and volume(bm) < 0:
        bmesh.ops.reverse_faces(bm, faces=bm.faces[:])
    for f in bm.faces:
        f.smooth = smooth
    me = bpy.data.meshes.new(name)
    bm.to_mesh(me)
    bm.free()
    me.materials.append(material(mat))
    o = bpy.data.objects.new(('low_' if LOW else '') + name, me)
    o['part'], o['host'], o['density'] = name, host or name, density
    COL.objects.link(o)
    return o


def bevel(o, width, segments=3, angle=30):
    """高模做圓倒角；低模只切一刀斜角（夠寬才切），輪廓不會尖得像紙盒。"""
    if o and width and (not LOW or width >= .006):
        m = o.modifiers.new('Bevel', 'BEVEL')
        m.width, m.segments, m.limit_method, m.angle_limit = width, lod(segments, 1), 'ANGLE', math.radians(angle)
        for p in o.data.polygons:
            p.use_smooth = True
    return o


def hull(name, pts, mat, bv=.006, **k):
    """8 個角點的塊：底面四點、頂面四點，同方向排列。"""
    bm = bmesh.new()
    v = [bm.verts.new(p) for p in pts]
    for f in ((3, 2, 1, 0), (4, 5, 6, 7), (0, 1, 5, 4), (1, 2, 6, 5), (2, 3, 7, 6), (3, 0, 4, 7)):
        bm.faces.new([v[i] for i in f])
    return bevel(obj(name, bm, mat, **k), bv)


def box(name, size, loc, mat, rot=(0, 0, 0), bv=.006, taper=1.0, rough=0.0, **k):
    """方塊。loc 是底面中心；taper 是頂面縮放；rough 是角點隨機偏移（公尺）。"""
    r, (x, y, z) = rng(name), (size[0] / 2, size[1] / 2, size[2])
    M = Matrix.Translation(loc) @ Euler([math.radians(a) for a in rot]).to_matrix().to_4x4()
    P = []
    for h, s in ((0, 1), (z, taper)):
        for a, b in ((-x, -y), (x, -y), (x, y), (-x, y)):
            P.append(M @ Vector((a * s + r.uniform(-rough, rough), b * s + r.uniform(-rough, rough), h + r.uniform(-rough, rough) * .5)))
    return hull(name, P, mat, bv, **k)


def rock(name, size, loc, mat, rot=(0, 0, 0), points=22, square=.55, low_points=None, bv=.008, **k):
    """凸的岩塊，loc 是中心。square 0＝橢球、1＝方塊。接 K.sculpt.chisel 就有崩角和敲鑿面。"""
    r = rng(name)
    M = Matrix.Translation(loc) @ Euler([math.radians(a) for a in rot]).to_matrix().to_4x4()
    bm = bmesh.new()
    for i in range(points):  # 均勻撒點再往方塊推
        z = 1 - 2 * (i + .5) / points
        a = i * 2.39996 + r.uniform(-.3, .3)
        d = Vector((math.cos(a) * math.sqrt(1 - z * z), math.sin(a) * math.sqrt(1 - z * z), z))
        d = d.lerp(d / max(abs(q) for q in d), square) * r.uniform(.93, 1.0)
        bm.verts.new(M @ Vector([d[j] * size[j] / 2 for j in range(3)]))
    q = bmesh.ops.convex_hull(bm, input=bm.verts[:])
    bmesh.ops.delete(bm, geom=list({v for v in q['geom_interior'] + q['geom_unused'] if isinstance(v, bmesh.types.BMVert)}), context='VERTS')
    bmesh.ops.dissolve_limit(bm, angle_limit=math.radians(8), verts=bm.verts[:], edges=bm.edges[:])
    return bevel(obj(name, bm, mat, **k), bv)


def _reduce(o, tris):
    """有機形的低模：減面。"""
    n = sum(len(p.vertices) - 2 for p in o.data.polygons)
    if LOW and tris and n > tris:
        m = o.modifiers.new('Reduce', 'DECIMATE')
        m.ratio, m.use_collapse_triangulate = tris / n, True


def flesh(name, limbs, mat, voxel=.012, relax=12, low_tris=3000, **k):
    """肌肉、樹幹、黏土：把很多顆橢圓膠囊融成一塊。limbs＝[(起點, 終點, 起點半徑, 終點半徑)]。
    四肢之間要留空隙，融在一起就不能綁骨架。"""
    bm = bmesh.new()
    for a, b, ra, rb in limbs:
        a, b = Vector(a), Vector(b)
        for i in range(9):
            t = i / 8
            bmesh.ops.create_icosphere(bm, subdivisions=3, radius=ra + (rb - ra) * t, matrix=Matrix.Translation(a.lerp(b, t)))
    k.setdefault('smooth', True)
    o = obj(name, bm, mat, **k)
    m = o.modifiers.new('Fuse', 'REMESH')
    m.mode, m.voxel_size, m.use_smooth_shade = 'VOXEL', voxel, True
    m = o.modifiers.new('Relax', 'SMOOTH')
    m.factor, m.iterations = .5, relax
    sculpt.apply(o)
    _reduce(o, low_tris)
    return o


def base(name, path, source, mat, height=None, low_tris=8000, edit=None, **k):
    """拿現成底模（例如 CC0 人體）進來改。source 是 .blend 裡的物件名；height 會等比縮放並把腳底放到 Z=0。
    edit(bm) 在縮放後呼叫，用來改比例。授權要自己確認並寫進規格書。"""
    with bpy.data.libraries.load(path) as (a, b):
        if source not in a.objects:
            raise SystemExit(f'BASE_FAILED {path} 沒有物件 {source}，有：{a.objects[:40]}')
        b.objects = [source]
    q = b.objects[0]
    bm = bmesh.new()
    bm.from_mesh(q.data)
    bm.transform(q.matrix_basis)
    bpy.data.objects.remove(q)
    z = [v.co.z for v in bm.verts]
    s = height / (max(z) - min(z)) if height else 1
    bm.transform(Matrix.Scale(s, 4) @ Matrix.Translation((0, 0, -min(z))))
    if edit:
        edit(bm)
    k.setdefault('smooth', True)
    o = obj(name, bm, mat, **k)
    _reduce(o, low_tris)
    return o


def lathe(name, profile, mat, seg=72, low_seg=28, bv=0, loc=(0, 0, 0), start=0.0, **k):
    """旋轉成形。profile＝[(半徑, 高)]，從底部中心沿外側往上排到頂部中心；半徑 0 會收成一點。"""
    n = lod(seg, low_seg)
    bm = bmesh.new()
    rings = []
    for r, z in profile:
        if r < 1e-6:
            rings.append([bm.verts.new((loc[0], loc[1], loc[2] + z))])
        else:
            rings.append([bm.verts.new((loc[0] + r * math.cos(start + TAU * i / n), loc[1] + r * math.sin(start + TAU * i / n), loc[2] + z)) for i in range(n)])
    for a, b in zip(rings, rings[1:]):
        for i in range(n):
            j = (i + 1) % n
            q = [a[i % len(a)], a[j % len(a)], b[j % len(b)], b[i % len(b)]]
            q = list(dict.fromkeys(q))
            if len(q) > 2:
                bm.faces.new(q)
    k.setdefault('smooth', True)
    return bevel(obj(name, bm, mat, **k), bv)


def ring(name, section, mat, seg=72, low_seg=28, loc=(0, 0, 0), start=0.0, bv=0, **k):
    """封閉斷面繞 Z 軸轉一圈：鐵箍、井圈、襯環、輪框。section＝[(半徑, 高)] 圍成一圈，不經過軸心。
    低模會把外側半徑往外推 1/cos(π/n)，多邊形的邊才不會凹進高模而透光；最內圈不動。"""
    n = lod(seg, low_seg)
    grow = 1 / math.cos(math.pi / n) if LOW else 1
    bm = bmesh.new()
    inner = min(r for r, _ in section)
    rings = [[bm.verts.new((loc[0] + q * math.cos(start + TAU * i / n), loc[1] + q * math.sin(start + TAU * i / n), loc[2] + z)) for i in range(n)] for q, z in ((r if r <= inner + 1e-6 else r * grow, z) for r, z in section)]  # 內圈不動，才貼得住裡面的東西
    for a, b in zip(rings, rings[1:] + rings[:1]):
        for i in range(n):
            j = (i + 1) % n
            bm.faces.new((a[i], a[j], b[j], b[i]))
    bmesh.ops.recalc_face_normals(bm, faces=bm.faces[:])
    return bevel(obj(name, bm, mat, **k), bv)


def slab(outline, depth):
    """正面輪廓 [(x, z)]，沿 Y 擠出 depth，前後置中。回傳 bmesh，刻刀也用這個。"""
    bm = bmesh.new()
    a, b = ([bm.verts.new((x, y, z)) for x, z in outline] for y in (-depth / 2, depth / 2))
    bm.faces.new(a)
    bm.faces.new(b[::-1])
    for i in range(len(a)):
        j = (i + 1) % len(a)
        bm.faces.new((a[i], b[i], b[j], a[j]))
    bmesh.ops.recalc_face_normals(bm, faces=bm.faces[:])
    return bm


def prism(name, outline, depth, mat, loc=(0, 0, 0), rot=(0, 0, 0), bv=.004, **k):
    """正面輪廓擠出的板件：拱、牌、圖紋。"""
    M = Matrix.Translation(loc) @ Euler([math.radians(q) for q in rot]).to_matrix().to_4x4()
    return bevel(obj(name, slab(outline, depth), mat, matrix=M, **k), bv)


def tube(name, pts, radius, mat, sides=16, low_sides=8, closed=False, **k):
    """沿路徑掃出的管。radius 可給單一值或每點一個。"""
    P = [Vector(p) for p in pts]
    n, s = len(P), lod(sides, low_sides)
    R = radius if isinstance(radius, (list, tuple)) else [radius] * n
    bm = bmesh.new()
    rings, up = [], None
    for i, p in enumerate(P):
        a, b = (P[i - 1], P[(i + 1) % n]) if closed else (P[max(0, i - 1)], P[min(n - 1, i + 1)])
        t = (b - a).normalized()
        up = (up - t * up.dot(t)).normalized() if up else t.orthogonal().normalized()
        w = t.cross(up)
        rings.append([bm.verts.new(p + (up * math.cos(TAU * j / s) + w * math.sin(TAU * j / s)) * R[i]) for j in range(s)])
    for i in range(n if closed else n - 1):
        a, b = rings[i], rings[(i + 1) % n]
        shift = min(range(s), key=lambda q: (a[0].co - b[q].co).length) if closed and i == n - 1 else 0
        for j in range(s):
            bm.faces.new((a[j], a[(j + 1) % s], b[(j + 1 + shift) % s], b[(j + shift) % s]))
    if not closed:
        bm.faces.new(rings[0][::-1])
        bm.faces.new(rings[-1])
    k.setdefault('smooth', True)
    return obj(name, bm, mat, **k)


def course(name, radius, z, height, depth, count, mat, gap=.005, start=0.0, arc=2, bv=.006, rough=.002, **k):
    """一圈砌石，每塊各自建模。石縫 gap 留 3–6 公釐，後面要另外放深色襯板，不然會透光。"""
    out = []
    for i in range(count):
        n, r = f'{name}_{i:02d}', rng(f'{name}_{i:02d}')
        a0, a1 = start + TAU * i / count, start + TAU * (i + 1) / count
        ro, ri = radius + r.uniform(-rough, rough), radius - depth
        g = gap / 2
        bm = bmesh.new()
        lay = []
        for h in (z + g, z + height - g):
            ring = [(ro, a0 + g / ro + (a1 - a0 - gap / ro) * j / arc) for j in range(arc + 1)]
            ring += [(ri, a0 + g / ri + (a1 - a0 - gap / ri) * j / arc) for j in range(arc, -1, -1)]
            lay.append([bm.verts.new((q * math.cos(a), q * math.sin(a), h)) for q, a in ring])
        lo, hi = lay
        m = len(lo)
        for j in range(m):
            bm.faces.new((lo[j], lo[(j + 1) % m], hi[(j + 1) % m], hi[j]))
        for j in range(arc):
            o = m - 1 - j
            bm.faces.new((lo[j + 1], lo[j], lo[o], lo[o - 1]))
            bm.faces.new((hi[j], hi[j + 1], hi[o - 1], hi[o]))
        out.append(bevel(obj(n, bm, mat, **k), bv, angle=50))
    return out


def carve(o, cutters):
    """刻槽，只做高模。cutters 是封閉的刀具零件，槽面沿用刀具的材質（例如發光）。
    用 MANIFOLD：EXACT 遇到互相重疊的筆畫會把整塊石頭挖空。被刻的零件和刀具都要封閉。"""
    if not o or LOW:
        return o
    for c in cutters:
        if c:
            for q in c.users_collection:
                q.objects.unlink(c)
            CUT.objects.link(c)
            m = o.modifiers.new('Carve', 'BOOLEAN')
            m.object, m.operation, m.solver, m.material_mode = c, 'DIFFERENCE', 'MANIFOLD', 'TRANSFER'
            o['carved'] = o.get('carved', 0) + 1
    return o


def _size(me):
    bm = bmesh.new()
    bm.from_mesh(me)
    v = volume(bm)
    bm.free()
    return v


def finalize():
    """套用全部修改器，寫入材質要用的頂點屬性：pos＝原始位置，rnd＝每件一個隨機值，edge＝離稜邊多遠。"""
    bpy.context.view_layer.update()
    dg = bpy.context.evaluated_depsgraph_get()
    done = []
    for o in COL.objects:
        me = bpy.data.meshes.new_from_object(o.evaluated_get(dg), preserve_all_data_layers=True, depsgraph=dg)
        me.transform(o.matrix_world)
        done.append((o, me))
    for o, me in done:
        if o.get('carved'):
            a, b = _size(o.data), _size(me)
            if not .6 * a < b < 1.05 * a:
                raise SystemExit(f"CARVE_FAILED {o['part']} 刻完體積 {a:.5f} → {b:.5f}，布林把零件挖壞了")
        if 'edge' not in me.attributes:  # 離稜邊多遠，材質用來做磨亮的邊
            bm = bmesh.new()
            bm.from_mesh(o.data)
            S = sculpt.sharp_edges(bm, 35)
            bm.free()
            P = np.empty(len(me.vertices) * 3)
            me.vertices.foreach_get('co', P)
            d = sculpt.segment_distance(P.reshape(-1, 3), S) if 0 < len(S) < 600 else np.full(len(me.vertices), .05)
            me.attributes.new('edge', 'FLOAT', 'POINT').data.foreach_set('value', np.minimum(d, .05).astype(np.float32))
        o.modifiers.clear()
        o.data = me
        o.matrix_world = Matrix()
        n = len(me.vertices)
        co = [0.0] * (n * 3)
        me.vertices.foreach_get('co', co)
        me.attributes.new('pos', 'FLOAT_VECTOR', 'POINT').data.foreach_set('vector', co)
        me.attributes.new('rnd', 'FLOAT', 'POINT').data.foreach_set('value', [rng(o['part']).random()] * n)
    bpy.context.view_layer.update()
    return [o for o, _ in done]


# ── 材質 ──
def color(h):
    h = h.lstrip('#')
    c = [int(h[i:i + 2], 16) / 255 for i in (0, 2, 4)]
    return (*[x / 12.92 if x <= .04045 else ((x + .055) / 1.055) ** 2.4 for x in c], 1)


class Mat:
    """節點小工具。只用頂點屬性與 AO，所以高模怎麼看、烘出來就怎麼樣；不要用看視角的節點（Fresnel、Layer Weight）。"""

    def __init__(s, name):
        s.m = material(name)
        t = s.t = s.m.node_tree
        t.nodes.clear()
        s.bsdf, out = t.nodes.new('ShaderNodeBsdfPrincipled'), t.nodes.new('ShaderNodeOutputMaterial')
        t.links.new(s.bsdf.outputs[0], out.inputs[0])
        s.pos, s.rnd = s.attr('pos', 'Vector'), s.attr('rnd', 'Fac')

    def node(s, kind, **k):
        n = s.t.nodes.new('ShaderNode' + kind)
        for a, b in k.items():
            setattr(n, a, b)
        return n

    def put(s, sock, v):
        if isinstance(v, bpy.types.NodeSocket):
            s.t.links.new(v, sock)
        elif isinstance(v, str):
            sock.default_value = color(v)
        else:
            sock.default_value = v

    def attr(s, name, out):
        return s.node('Attribute', attribute_name=name).outputs[out]

    def math(s, op, a, b=0.0):
        n = s.node('Math', operation=op)
        s.put(n.inputs[0], a)
        s.put(n.inputs[1], b)
        return n.outputs[0]

    def scale(s, v, k):
        n = s.node('VectorMath', operation='MULTIPLY')
        s.put(n.inputs[0], v)
        s.put(n.inputs[1], k)
        return n.outputs[0]

    def noise(s, scale, detail=4, rough=.55, pos=None, shift=True):
        """每件零件的紋理錯開，避免整面牆同一片花紋。"""
        p = pos or s.pos
        if shift:
            n = s.node('VectorMath', operation='ADD')
            c = s.node('CombineXYZ')
            for i, q in enumerate((7.3, 3.1, 5.7)):
                s.put(c.inputs[i], s.math('MULTIPLY', s.rnd, q))
            s.put(n.inputs[0], p)
            s.put(n.inputs[1], c.outputs[0])
            p = n.outputs[0]
        n = s.node('TexNoise')
        s.put(n.inputs['Vector'], p)
        n.inputs['Scale'].default_value, n.inputs['Detail'].default_value, n.inputs['Roughness'].default_value = scale, detail, rough
        return next(o for o in n.outputs if o.type == 'VALUE')

    def ramp(s, v, a, b, lo=0.0, hi=1.0):
        n = s.node('MapRange', interpolation_type='SMOOTHSTEP')
        for i, q in enumerate((v, a, b, lo, hi)):
            s.put(n.inputs[i], q)
        return n.outputs[0]

    def mix(s, f, a, b, blend='MIX'):
        n = s.node('Mix', data_type='RGBA', blend_type=blend)
        s.put(n.inputs[0], f)
        c = [i for i in n.inputs if i.type == 'RGBA']
        s.put(c[0], a)
        s.put(c[1], b)
        return next(o for o in n.outputs if o.type == 'RGBA')

    def cavity(s, dist):
        """凹處 1、開闊處 0。"""
        n = s.node('AmbientOcclusion', samples=8, only_local=True)
        n.inputs['Distance'].default_value = dist
        return s.math('SUBTRACT', 1.0, n.outputs['AO'])

    def worn(s, width):
        """稜邊 1、平面 0，斷斷續續。"""
        return s.math('MULTIPLY', s.ramp(s.attr('edge', 'Fac'), width, width * .15), s.ramp(s.noise(40, 3), .36, .62, .1, 1))

    def cells(s, scale, shift=0.0):
        """碎面：回傳每片的隨機深淺、離交界多遠。"""
        w = s.node('VectorMath', operation='MULTIPLY_ADD')
        n = s.node('TexNoise')
        n.inputs['Scale'].default_value = 9
        s.put(n.inputs['Vector'], s.pos)
        s.put(w.inputs[0], next(o for o in n.outputs if o.type == 'RGBA'))
        s.put(w.inputs[1], (.035,) * 3)
        o = s.node('VectorMath', operation='ADD')
        s.put(o.inputs[0], s.pos)
        c = s.node('CombineXYZ')
        for i, q in enumerate((7.3, 3.1, 5.7)):
            s.put(c.inputs[i], s.math('ADD', s.math('MULTIPLY', s.rnd, q), shift))
        s.put(o.inputs[1], c.outputs[0])
        s.put(w.inputs[2], o.outputs[0])
        a, b = s.node('TexVoronoi'), s.node('TexVoronoi', feature='DISTANCE_TO_EDGE')
        for q in (a, b):
            q.inputs['Scale'].default_value = scale
            s.put(q.inputs['Vector'], w.outputs[0])
        e = s.node('SeparateColor')
        s.put(e.inputs[0], a.outputs['Color'])
        return e.outputs[0], b.outputs['Distance']

    def grey(s, v):
        c = s.node('CombineColor')
        for i in range(3):
            s.put(c.inputs[i], v)
        return c.outputs[0]

    def bump(s, h, dist):
        n = s.node('Bump')
        n.inputs['Distance'].default_value = dist
        s.put(n.inputs['Height'], h)
        s.put(s.bsdf.inputs['Normal'], n.outputs[0])

    def set(s, **k):
        for a, b in k.items():
            s.put(s.bsdf.inputs[a.replace('_', ' ')], b)


def stone(name, light='cfcdc8', dark='b4b2ad', warm='c4beb3', stain='8b8882', joint='4c453c', worn='eae8e2', rough=(.64, .82)):
    """淺色切石。深色石、砂岩只要換色碼。"""
    s = Mat(name)
    c = s.mix(s.ramp(s.noise(11, 5, .6), .34, .68), light, dark)
    c = s.mix(s.ramp(s.noise(5, 3), .46, .66, 0, .5), c, warm)
    f1, _ = s.cells(16)
    f2, _ = s.cells(36, 4)
    t = s.math('MULTIPLY', s.ramp(s.rnd, 0, 1, .86, 1.10), s.math('MULTIPLY', s.ramp(f1, 0, 1, .94, 1.05), s.ramp(f2, 0, 1, .95, 1.04)))
    c = s.mix(1.0, c, s.grey(t), 'MULTIPLY')
    streak = s.noise(46, 4, .6, s.scale(s.pos, (1, 1, .1)))  # 雨痕
    c = s.mix(s.math('MULTIPLY', s.ramp(streak, .52, .70), .3), c, stain)
    c = s.mix(s.math('MULTIPLY', s.ramp(s.noise(30, 4), .60, .72), .22), c, stain)
    c = s.mix(s.worn(.0055), c, worn)
    c = s.mix(s.ramp(s.cavity(.022), .06, .70, 0, .85), c, joint)  # 壓暗放最後：遊戲裡石縫靠底色才看得出來
    s.set(Base_Color=c, Roughness=s.ramp(s.noise(30, 3), .3, .7, *rough))
    s.bump(s.noise(165, 3), .0005)
    return s


def metal(name, base='55585d', dark='26282c', worn='b9bcc0', rough=(.30, .48)):
    s = Mat(name)
    c = s.mix(s.ramp(s.noise(15, 5, .62), .34, .68), base, dark)
    c = s.mix(s.worn(.004), c, worn)
    tarnish = s.ramp(s.cavity(.016), .06, .64, 0, .9)
    c = s.mix(tarnish, c, '15161a')
    s.set(Base_Color=c, Metallic=s.ramp(tarnish, .2, 1, .88, .6), Roughness=s.ramp(s.noise(36, 4, .65), .25, .75, *rough))
    s.bump(s.noise(130, 3), .0003)
    return s


def wood(name, light='7a5a3a', dark='3b2a1c', axis='z'):
    s = Mat(name)
    k = tuple(.07 if a == axis else 1 for a in 'xyz')
    g = s.noise(55, 5, .6, s.scale(s.pos, k))
    c = s.mix(s.ramp(g, .35, .66), light, dark)
    c = s.mix(s.ramp(s.cavity(.02), .15, .7, 0, .85), c, '1c130c')
    s.set(Base_Color=c, Roughness=s.ramp(g, .3, .7, .6, .85))
    s.bump(g, .0016)
    return s


def glow(name, colour='ffb45a', strength=2.0, deep='c24a12'):
    s = Mat(name)
    c = s.mix(s.ramp(s.noise(11, 3, shift=False), .36, .64), deep, colour)
    s.set(Base_Color='120c08', Roughness=.6, Emission_Color=c, Emission_Strength=strength)
    return s


def flat(name, colour='1d1915', rough=.95):
    s = Mat(name)
    s.set(Base_Color=colour, Roughness=rough)
    return s


import sculpt  # noqa: E402  放最後：sculpt 也會用到這個模組
