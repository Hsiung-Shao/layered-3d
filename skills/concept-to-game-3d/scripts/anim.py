"""做動作、逐格檢查、連拍。動作全部原地播放，往前的位移由遊戲給。
blender -b <out/char/名字_rig.blend> --python-exit-code 1 -P anim.py -- <模型資料夾> [動作名,…] [--no-shots]
讀 <資料夾>/anims.py：裡面定義 CLIPS = {'Idle': 函式, …}，函式回傳 (影格清單, 資訊)。anims.py 可直接用 A.<函式>。

角度規則（度）：X 正＝往前彎、腿手往後擺；X 負＝抬腿抬手、彎手肘；Y 正＝右手側抬高方向；Z 正＝往角色左手邊轉。
影格：dict(r={骨: (x, y, z)}, loc=骨盆位移, legs={'l': plant/gait 的結果, 'r': …})"""
import math
import os
import sys

import bpy
import numpy as np
from mathutils import Matrix, Vector

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import common as C  # noqa: E402
import rig as R  # noqa: E402

V, TAU, FPS = Vector, math.tau, 30
cos = lambda t: math.cos(TAU * t)
sin = lambda t: math.sin(TAU * t)
FOOT = {}  # 腳的關節位置，main 由 rig.json 填


def ease(x):
    x = min(max(x, 0), 1)
    return x * x * (3 - 2 * x)


def rx(a):
    return Matrix.Rotation(math.radians(a), 3, 'X')


class FK:
    """自己算骨架，最後一次寫回，不必每轉一根就更新場景。腿是兩節 IK。"""

    def __init__(s, arm):
        s.arm, s.B, s.over = arm, list(arm.data.bones), 0
        s.par = {b.name: b.parent.name if b.parent else None for b in s.B}
        s.rest = {b.name: b.matrix_local.copy() for b in s.B}

    def pose(s, r, loc=(0, 0, 0), legs=None, move=None):
        P = {}
        for b in s.B:
            n, q = b.name, s.par[b.name]
            m = P[q] @ s.rest[q].inverted() if q else Matrix()
            if n == 'pelvis':
                m = m @ Matrix.Translation(loc)
            elif move and n in move:
                m = m @ Matrix.Translation(move[n])
            e = [math.radians(a) for a in r.get(n, (0, 0, 0))]
            h = s.rest[n].translation
            q3 = (Matrix.Rotation(e[0], 3, 'X') @ Matrix.Rotation(e[1], 3, 'Y') @ Matrix.Rotation(e[2], 3, 'Z')).to_4x4()
            P[n] = m @ Matrix.Translation(h) @ q3 @ Matrix.Translation(-h) @ s.rest[n]
            if legs and n[:-2] in ('thigh', 'calf', 'foot', 'ball'):
                s.leg(P, n, *legs[n[-1]])
        P.update(R.helpers(P, s.rest))
        for n, m in P.items():
            q = s.par[n]
            rel = s.rest[q].inverted() @ s.rest[n] if q else s.rest[n]
            s.arm.pose.bones[n].matrix_basis = rel.inverted() @ (P[q].inverted() if q else Matrix()) @ m
        s.P = P
        return P

    def leg(s, P, n, ankle, pitch, toe, yaw, w=1):
        part, sd = n[:-2], n[-1]
        m = P[n]
        fk, h = m.to_quaternion(), m.translation.copy()
        if part == 'thigh':
            a, b = ((s.rest[y + sd].translation - s.rest[x + sd].translation).length for x, y in (('thigh_', 'calf_'), ('calf_', 'foot_')))
            d = V(ankle) - h
            if w > .99:
                s.over = max(s.over, d.length - (a + b))
            L, u = min(d.length, (a + b) * .9995), d.normalized()
            f = V((.1 if sd == 'l' else -.1, -1, 0))  # 膝蓋朝前、微微朝外
            f = (f - u * f.dot(u)).normalized()
            x = (a * a - b * b + L * L) / (2 * L)
            s.K, s.A = h + u * x + f * math.sqrt(max(a * a - x * x, 0)), h + u * L
        if part in ('thigh', 'calf'):
            to = s.K if part == 'thigh' else s.A
            q = (m.to_3x3() @ V((0, 1, 0))).rotation_difference(to - h) @ fk
        else:
            q = (Matrix.Rotation(math.radians(yaw), 3, 'Z') @ rx(pitch if part == 'foot' else toe) @ s.rest[n].to_3x3()).to_quaternion()
        P[n] = Matrix.LocRotScale(h, fk.slerp(q, w), None)


# ── 腳 ──
def _m(p, sd):
    return V((p[0] if sd == 'l' else -p[0], p[1], p[2]))


def plant(sd, out=0, back=0, pitch=0, yaw=0):
    """踩在地上的腳。out 往外、back 往後；pitch 正＝踮腳（繞腳掌），負＝翹腳尖（繞腳跟）。"""
    yw = yaw if sd == 'l' else -yaw
    c, o = _m(FOOT['ball'] if pitch >= 0 else FOOT['heel'], sd), _m(FOOT['ankle'], sd)
    p = o + Matrix.Rotation(math.radians(yw), 3, 'Z') @ (c - o + rx(pitch) @ (o - c))
    return p + V((out if sd == 'l' else -out, back, 0)), pitch, min(pitch, 0), yw, 1


def gait(sd, p, v, T, beta, mid=0, lift=.05, toeoff=40, inward=.01):
    """走跑的一隻腳。p 相位，0＝踩下；v 公尺／秒；T 一輪幾秒；beta 站立期比例（走約 .55–.6，跑 < .4）。
    站立期腳跟著地面往後，速度剛好是 v，所以不會滑步。"""
    S = v * T * beta
    p %= 1

    def stance(q):
        pitch = -9 * (1 - ease(q / .16)) + toeoff * ease((q - .42) / .58) ** 1.3
        a, pt, toe, _, _ = plant(sd, -inward, 0, pitch)
        return a + V((0, mid - S / 2 + S * q, 0)), pt, toe
    if p < beta:
        return (*stance(p / beta), 0, 1)
    u = (p - beta) / (1 - beta)
    (a1, p1, _), (a0, p0, _) = stance(1), stance(0)
    d = v * T * (1 - beta)
    y = (2 * u**3 - 3 * u * u + 1) * a1.y + (u**3 - 2 * u * u + u) * d + (-2 * u**3 + 3 * u * u) * a0.y + (u**3 - u * u) * d * .6
    z = a1.z + (a0.z - a1.z) * ease(u) + lift * math.sin(math.pi * u ** .85) ** 1.2
    pt = p1 + (p0 - p1) * ease(u / .9) + 16 * math.sin(math.pi * min(u / .5, 1))
    bend = p1 * (1 - ease(u / .45))
    o, j, h = (_m(FOOT[k], sd) for k in ('ankle', 'ball', 'heel'))
    tip, toe = (rx(pt) @ (j - o) + rx(pt - bend) @ FOOT['tip']).z, (rx(pt) @ (j - o)).z - j.z
    return V((a0.x, y, max(z, .006 - min(tip, toe, (rx(pt) @ (h - o)).z)))), pt, pt - bend, 0, 1  # 擺腿時腳尖、腳跟不准插進地面


def spring(x, hz=3, damp=.3, loops=1):
    """被帶動的軟東西（肚子、垂飾）：x 是每格加速度，回傳跟著晃的量。循環動作 loops 給 4 以上。"""
    w, y, vy, out = TAU * hz, 0, 0, []
    for k in range(len(x) * loops):
        for _ in range(8):
            vy += (-w * w * y - 2 * damp * w * vy + x[k % len(x)]) / FPS / 8
            y += vy / FPS / 8
        out.append(y)
    return out[-len(x):]


# ── 動作範本 ──
def walk(v, T=.8, beta=.58, drop=.03, bob=.012, lean=6, yaw=7, sway=3, lift=.05, toeoff=34, arms=22, base=None):
    """走路。v 一定要用遊戲裡的移動速度。步幅 = v*T，太大（超過腿長約 1.1 倍）就縮短 T。base 是疊加的固定姿勢。"""
    n = round(T * FPS)
    F, two = [], lambda t: cos(2 * t)
    for k in range(n + 1):
        t = k / n
        m, lag = t - beta / 2, t - .06
        legs = {'l': gait('l', t, v, n / FPS, beta, 0, lift, toeoff), 'r': gait('r', t + .5, v, n / FPS, beta, 0, lift, toeoff)}
        r = {'pelvis': (lean * .2 + 2 * two(m), -sway * cos(m), -yaw * cos(t)), 'spine_01': (lean * .4, sway * .9 * cos(m - .02), yaw * .8 * cos(t - .02)),
             'spine_02': (lean * .25 + 2 * two(m - .05), sway * .8 * cos(m - .04), yaw * .8 * cos(t - .04)), 'spine_03': (lean * .15 + 1.5 * two(m - .08), sway * .4 * cos(m - .06), yaw * .6 * cos(lag)),
             'neck_01': (-lean * .35, -sway * .4 * cos(m - .06), -yaw * .6 * cos(lag)), 'head': (-lean * .45 - 2 * two(m - .12), -sway * .5 * cos(m - .08), -yaw * .6 * cos(lag)),
             'clavicle_l': (0, 3 * two(m - .1), 5 * cos(lag)), 'clavicle_r': (0, -3 * two(m - .1), 5 * cos(lag)),
             'upperarm_l': (arms * cos(t - .04), 0, 0), 'lowerarm_l': (-18 + arms * .5 * cos(t - .10), 0, 0), 'hand_l': (6 * cos(t - .2), 0, 0),
             'upperarm_r': (-arms * cos(t - .04), 0, 0), 'lowerarm_r': (-18 - arms * .5 * cos(t - .10), 0, 0), 'hand_r': (-6 * cos(t - .2), 0, 0)}
        for b, q in (base or {}).items():
            r[b] = tuple(np.array(r.get(b, (0, 0, 0))) + q)
        F.append(dict(r=r, loc=(sway * .0055 * cos(m), 0, -drop - bob * two(m - .02)), legs=legs))
    return F, dict(loop=True, v=v, beta=beta, stride=n / FPS)


def idle(ready, seconds=3.0, breath=1.0, sway=1.0):
    """呼吸加重心左右移。ready 是站姿，格式同 keyed 的通道。"""
    n, F = round(seconds * FPS), []
    for k in range(n + 1):
        t = k / n
        b, w = lambda d=0: breath * cos(2 * (t - d)), sway * sin(t)
        r = {c: np.array(v, float) for c, v in ready.items()}
        for c, d in {'pelvis': (0, -1.5 * w, 1.5 * w), 'spine_01': (b(.02), 1.6 * w, 0), 'spine_02': (-2 * b(.04), w, -1.5 * sin(t - .05)), 'spine_03': (-2 * b(.06), 0, -1.5 * sin(t - .08)),
                     'neck_01': (1.3 * b(.08), 0, 2 * sin(t - .1)), 'head': (1.6 * b(.12), -1.5 * sin(t - .1), 4 * sin(t - .12)), 'clavicle_l': (0, 2.5 * b(.06), 0), 'clavicle_r': (0, -2.5 * b(.06), 0),
                     'upperarm_l': (2 * b(.1), -b(.1), 0), 'upperarm_r': (2 * b(.1), b(.1), 0), 'lowerarm_l': (3 * b(.14), 0, 0), 'lowerarm_r': (3 * b(.13), 0, 0)}.items():
            r[c] = r.get(c, np.zeros(3)) + d
        r['loc'] = r.get('loc', np.zeros(3)) + (.01 * w, 0, .004 * b(.02) - .004)
        F.append(r)
    return feet(F), dict(loop=True, v=0)


def keyed(keys, seconds, late=None):
    """關鍵姿勢。keys＝[(秒, {通道: (x, y, z)})]，沒寫的通道沿用前一個；單調三次插值，不會衝過頭。
    通道：骨名、loc（骨盆位移）、fl／fr（左右腳：往外, 往後, 踮腳角）。late＝{骨: 晚幾格}，末端晚一點才有重量感。"""
    cur, K, late = {}, [], late or {}
    names = {c for _, d in keys for c in d} | {'loc', 'fl', 'fr'}
    for t, d in keys:
        cur = {**({} if d is keys[0][1] else cur), **d}  # 最後用同一個起始姿勢＝完全回到起點
        K.append({c: np.array(cur.get(c, (0, 0, 0)), float) for c in names})
    T = np.array([t for t, _ in keys]) * FPS
    n, h = round(seconds * FPS), np.diff(T)
    out = [{} for _ in range(n + 1)]
    for c in names:
        Y = np.array([q[c] for q in K])
        D = np.diff(Y, axis=0) / h[:, None]
        M = np.zeros_like(Y)
        a, b = D[:-1], D[1:]
        M[1:-1] = np.where(a * b > 0, 2 * a * b / np.where(a + b == 0, 1, a + b), 0)
        for k in range(n + 1):
            lag = late.get(c, 0)
            x = min(max(k - lag * min(1, (n - k) / max(3 * lag, 1)), T[0]), T[-1])  # 收尾前把延遲收掉，頭尾才接得上
            i = min(np.searchsorted(T, x, 'right') - 1, len(T) - 2)
            u, w = (x - T[i]) / h[i], h[i]
            out[k][c] = (2 * u**3 - 3 * u * u + 1) * Y[i] + (u**3 - 2 * u * u + u) * w * M[i] + (-2 * u**3 + 3 * u * u) * Y[i + 1] + (u**3 - u * u) * w * M[i + 1]
    return feet(out)


def feet(F):
    """把 fl／fr 換成腿的 IK 目標。"""
    out = []
    for f in F:
        f = {c: tuple(x) for c, x in f.items()}
        legs = {s: plant(s, *f.pop('f' + s, (0, 0, 0))) for s in 'lr'}
        out.append(dict(loc=f.pop('loc', (0, 0, 0)), legs=legs, r=f))
    return out


# ── 寫入、檢查 ──
def write(cfg, arm, name, F, info):
    act = bpy.data.actions.new(f"A_{cfg['name']}_{name}")
    act.use_fake_user = True
    arm.animation_data_create()
    arm.animation_data.action = act
    fk, last = FK(arm), {}
    unknown = {b for f in F for b in f['r']} - set(fk.rest)
    if unknown:
        sys.exit(f'ANIM_FAILED {name} 用到不存在的骨：{sorted(unknown)}')
    for k, f in enumerate(F):
        fk.pose(f['r'], f['loc'], f['legs'], f.get('move'))
        for b in arm.pose.bones:
            q = b.matrix_basis.to_quaternion()
            if b.name in last and q.dot(last[b.name]) < 0:
                q.negate()
            b.rotation_quaternion = last[b.name] = q
            b.keyframe_insert('rotation_quaternion', frame=k)
            if b.name == 'pelvis' or b.name in f.get('move', ()):
                b.keyframe_insert('location', frame=k)
    for q, d in (('loop', False), ('v', 0.), ('hit', -1), ('beta', 0.), ('stride', 0.)):
        act[q] = info.get(q, d)
    act.use_frame_range, act.frame_start, act.frame_end, act.use_cyclic = True, 0, len(F) - 1, bool(info.get('loop'))
    print('ANIM %s %d 格 %.2f 秒，腿不夠長 %.1f mm' % (name, len(F) - 1, (len(F) - 1) / FPS, max(fk.over, 0) * 1000))
    return act, fk.over


def check(cfg, arm, sk, weapon, act, over, X):
    """頭尾差、插地、滑步、突跳、穿插。"""
    H, sc, bad = cfg['height'], bpy.context.scene, []
    name, n = act.name.split('_', 2)[-1], int(act.frame_end)
    g = {x.index: x.name for x in sk.vertex_groups}
    rest = np.array([v.co for v in sk.data.vertices])
    sole = {}
    for s in 'lr':
        i = [k for k, v in enumerate(sk.data.vertices) if sum(q.weight for q in v.groups if g[q.group] in ('foot_' + s, 'ball_' + s)) > .9 and rest[k, 1] < FOOT['ball'][1] + .03 * H]
        sole[s] = [k for k in i if rest[k, 2] < rest[i, 2].min() + .012 * H]
    P, hit = [], {}
    for k in range(n + 1):
        sc.frame_set(k)
        P.append(geo_co(sk))
        for q, c in X.more().items():
            hit.setdefault(q, []).append((k, c))
    P = np.array(P)
    say = lambda *x: print('CHK', name, *x)
    gap, low = np.abs(P[0] - P[-1]).max() * 1000, P[:, :, 2].min() * 1000
    step = np.linalg.norm(np.diff(P, axis=0), axis=2).max(1) * 1000
    say('頭尾差 %.2f mm，最低 %.1f mm，單格最大移動 mm %s' % (gap, low, step.round().astype(int).tolist()))
    if act['loop'] and gap > 1:
        bad.append(f'頭尾差 {gap:.1f} mm，循環會跳一下')
    if low < -8 * H:
        k, i = np.unravel_index(P[:, :, 2].argmin(), P.shape[:2])
        b = g[max(sk.data.vertices[int(i)].groups, key=lambda q: q.weight).group]
        bad.append(f'插進地面 {-low:.1f} mm（第 {k} 格，{b}，靜止位置 {rest[i].round(3).tolist()}）')
    if over > .002:
        bad.append(f'腿不夠長 {over * 1000:.0f} mm：骨盆降低、步幅縮小或 T 縮短')
    if n > 4:
        pad = np.concatenate([step[-2:], step, step[:2]]) if act['loop'] else np.pad(step, 2, 'edge')
        near = np.array([np.median(np.r_[pad[i:i + 2], pad[i + 3:i + 5]]) for i in range(len(step))])
        jump = np.where((step > near * 3 + 10 * H))[0]
        if len(jump) and act['hit'] < 0:
            bad.append(f'第 {jump.tolist()} 格突然跳動')
    for s, off in (('l', 0), ('r', .5)):
        f = P[:, sole[s]].mean(1)
        if act['v']:
            m = act['stride'] * FPS
            ph = {i: (i / m + off) % 1 for i in range(n)}
            w = np.array([f[i] - (0, act['v'] * ph[i] * m / FPS, 0) for i in ph if .06 < ph[i] / act['beta'] < .8])
        else:
            w = f[f[:, 2] < f[:, 2].min() + .01 * H]
        slip = np.ptp(w[:, :2], axis=0).max() * 1000 if len(w) else 0
        say('腳 %s 滑步 %.1f mm（%d 格）' % (s, slip, len(w)))
        if slip > 5 * max(H, 1):
            bad.append(f'腳 {s} 滑步 {slip:.1f} mm')
    for q, L in hit.items():
        w = max(L, key=lambda t: t[1])
        say('NOTE 穿插 %s：%d 格，最多在第 %d 格（%d 面），請看圖' % (q, len(L), w[0], w[1]))
    say('不通過' if bad else '通過', bad)
    return bad


def geo_co(o):
    return R.geo(o)[0]


def film(cfg, act, shots=8):
    """連拍：每個動作取 8 格，正面斜角、側面、遊戲俯角。"""
    n = int(act.frame_end)
    name = act.name.split('_', 2)[-1]
    for i in range(shots):
        k = round(i * n / shots) if act['loop'] else round(i * n / (shots - 1))
        if act['hit'] >= 0 and abs(k - act['hit']) <= n / shots / 2:
            k = int(act['hit'])  # 打中的那格一定要拍到
        bpy.context.scene.frame_set(k)
        C.shoot(cfg, [x for x in ('q45', 'left', 'game') if x in cfg['views']], os.path.join('char', f'film_{name}_{i}'), 420)


def main():
    a = C.args()
    cfg = R.load(a[0])
    want = a[1].split(',') if len(a) > 1 and not a[1].startswith('--') else None
    O = bpy.data.objects
    arm, sk, weapon = O[cfg['name'] + '_Rig'], O['SK_' + cfg['name']], O.get(f"SM_{cfg['name']}_Weapon")
    for k in ('ankle', 'ball', 'heel'):
        FOOT[k] = R.joint(cfg, k)
    q = R.joint(cfg, 'toe')
    FOOT['tip'] = V((q.x, q.y, 0)) - FOOT['ball']  # 腳尖底部，不是骨頭末端
    bpy.context.scene.render.fps = FPS
    bpy.context.preferences.edit.keyframe_new_interpolation_type = 'LINEAR'
    path = os.path.join(a[0], 'anims.py')
    with open(path, encoding='utf8') as f:
        ns = {'A': sys.modules[__name__], 'math': math, 'np': np, 'cfg': cfg}
        exec(compile(f.read(), path, 'exec'), ns)
    for x in list(bpy.data.actions):
        bpy.data.actions.remove(x)
    R.reset(arm)
    X = R.Cross(sk, weapon)
    if '--no-shots' not in a:
        C.stage_light()
        C.engine('eevee')
    bad = {}
    for name, fn in ns['CLIPS'].items():
        if want and name not in want:
            continue
        R.reset(arm)
        act, over = write(cfg, arm, name, *fn())
        q = check(cfg, arm, sk, weapon, act, over, X)
        if q:
            bad[name] = q
        if '--no-shots' not in a:
            film(cfg, act)
    for x in [x for x in O if x.type in ('LIGHT', 'CAMERA') or x.name == 'Ground']:
        O.remove(x)
    bpy.ops.wm.save_as_mainfile(filepath=os.path.join(cfg['char'], cfg['name'] + '_anim.blend'))
    print('ANIM_CHECK', '不通過' if bad else '通過', bad or '', flush=True)
    if bad:
        sys.exit(1)


if __name__ == '__main__':
    sys.modules['anim'] = sys.modules[__name__]
    main()
