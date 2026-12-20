"""Blender 端共用：讀設定、跑階段、燈光、鏡頭、算圖。"""
import json
import math
import os
import sys

import bpy
from mathutils import Vector

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import kit as K  # noqa: E402

DEFAULT_VIEWS = {'front': (0, 8), 'left': (-90, 8), 'back': (180, 10), 'right': (90, 8), 'q45': (-45, 16), 'q45b': (135, 16), 'game': (-20, 62)}


def args():
    return sys.argv[sys.argv.index('--') + 1:] if '--' in sys.argv else []


def load(folder):
    folder = os.path.abspath(folder)
    with open(os.path.join(folder, 'model.json'), encoding='utf8') as f:
        c = json.load(f)
    c['dir'], c['out'] = folder, os.path.join(folder, 'out')
    c.setdefault('stages', ['l1', 'l2', 'l3', 'mat'])
    c['views'] = {**DEFAULT_VIEWS, **c.get('views', {})}
    if 'game_pitch' in c:
        c['views']['game'] = (c['views']['game'][0], c['game_pitch'])
    os.makedirs(c['out'], exist_ok=True)
    return c


def run_stages(cfg, last, low):
    """跑到 last 這一階段為止。每次都從頭重建，改參數不會留下舊零件。"""
    K.begin(low)
    names = cfg['stages'][:cfg['stages'].index(last) + 1]
    g = {'K': K, 'bpy': bpy, 'math': math, 'Vector': Vector, 'CFG': cfg, 'LOW': low, 'H': cfg['height']}
    for s in names:
        p = os.path.join(cfg['dir'], s + '.py')
        with open(p, encoding='utf8') as f:
            exec(compile(f.read(), p, 'exec'), g)
    return K.finalize()


def gpu():
    """只開一種顯示卡介面：獨顯和內顯混用會記憶體配置失敗。"""
    p = bpy.context.preferences.addons['cycles'].preferences
    for t in ('OPTIX', 'CUDA', 'METAL', 'HIP', 'ONEAPI'):
        try:
            p.compute_device_type = t
        except TypeError:
            continue
        p.refresh_devices()
        if any(d.type == t for d in p.devices):
            for d in p.devices:
                d.use = d.type == t
            return t
    return None


def engine(quality, samples=48):
    sc = bpy.context.scene
    if quality == 'cycles':
        sc.render.engine = 'CYCLES'
        sc.cycles.device = 'GPU' if gpu() else 'CPU'
        sc.cycles.samples, sc.cycles.use_denoising = samples, True
        sc.render.use_persistent_data = True  # 連拍多張不必每張重算修改器
    else:
        sc.render.engine = 'BLENDER_EEVEE'
        sc.eevee.taa_render_samples = 16


def stage_light(ground=True):
    """白天光、中性底。所有關卡都用同一組，前後才能比。"""
    sc = bpy.context.scene
    sc.view_settings.view_transform = 'Standard'
    sc.view_settings.exposure = -.4
    w = bpy.data.worlds.new('Review')
    sc.world = w
    w.use_nodes = True
    b = next(n for n in w.node_tree.nodes if n.type == 'BACKGROUND')
    b.inputs[0].default_value, b.inputs[1].default_value = (.62, .65, .7, 1), .8
    for rx, rz, e, a in ((48, -42, 3.0, 2), (60, 120, .9, 25)):
        l = bpy.data.lights.new('Sun', 'SUN')
        l.energy, l.angle = e, math.radians(a)
        o = bpy.data.objects.new('Sun', l)
        o.rotation_euler = (math.radians(rx), 0, math.radians(rz))
        o['rz'] = o.rotation_euler.z
        sc.collection.objects.link(o)
    if ground:
        me = bpy.data.meshes.new('Ground')
        me.from_pydata([(-30, -30, 0), (30, -30, 0), (30, 30, 0), (-30, 30, 0)], [], [(0, 1, 2, 3)])
        g = bpy.data.objects.new('Ground', me)
        me.materials.append(K.flat('M_ReviewGround', '8d8f8c').m)
        sc.collection.objects.link(g)


def camera():
    sc = bpy.context.scene
    if not sc.camera:
        sc.camera = bpy.data.objects.new('Cam', bpy.data.cameras.new('Cam'))
        sc.collection.objects.link(sc.camera)
    return sc.camera


def direction(az, el):
    a, e = math.radians(az), math.radians(el)
    return Vector((math.sin(a) * math.cos(e), -math.cos(a) * math.cos(e), math.sin(e)))


def shoot(cfg, names, prefix, size=1024):
    """views 的值：(方位, 仰角) 整體照；(方位, 仰角, 距離, 目標高[, 目標 x, 目標 y]) 特寫。'match' 用概念圖的鏡頭。"""
    sc, cam, H, done = bpy.context.scene, camera(), cfg['height'], []
    R = max(H, cfg.get('width', H))
    ground = bpy.data.objects.get('Ground')
    for n in names:
        sc.render.resolution_x = sc.render.resolution_y = size
        cam.data.shift_x = cam.data.shift_y = 0
        if n == 'match':
            q = cfg['camera']
            w, h = q['size']
            sc.render.resolution_x, sc.render.resolution_y = w, h
            az, el, dist, t = q['az'], q['el'], q['dist'], Vector(q['target'])
            cam.data.sensor_fit, cam.data.lens = 'HORIZONTAL', q['focal_px'] * cam.data.sensor_width / w
        else:
            v = cfg['views'][n]
            az, el = v[:2]
            dist = v[2] if len(v) > 2 else R * 3.1
            t = Vector((v[4] if len(v) > 4 else 0, v[5] if len(v) > 5 else 0, v[3] if len(v) > 3 else H * .48))
            cam.data.sensor_fit, cam.data.lens = 'AUTO', 80 if len(v) <= 2 else 60
        d = direction(az, el)
        cam.data.clip_start, cam.data.clip_end = .01, 200
        cam.location = t + d * dist
        cam.rotation_euler = d.to_track_quat('Z', 'Y').to_euler()
        for o in sc.objects:  # 光跟著鏡頭轉，背面才看得清楚
            if o.type == 'LIGHT' and 'rz' in o:
                o.rotation_euler.z = o['rz'] + math.radians(az)
        clear = n == 'match' or cfg.get('transparent')
        sc.render.film_transparent = bool(clear)
        if ground:
            ground.hide_render = bool(clear)
        sc.render.filepath = os.path.join(cfg['out'], f'{prefix}_{n}.png')
        bpy.ops.render.render(write_still=True)
        done.append(sc.render.filepath)
    return done
