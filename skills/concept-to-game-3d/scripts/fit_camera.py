"""從概念圖反推鏡頭，之後才能同視角疊圖。只需要 numpy。
python fit_camera.py <模型資料夾> <points.json>
points.json：{"size":[寬,高], "points":[{"name":"…","px":[x,y],"xyz":[X,Y,Z]}, …]}，至少 6 點，高低、前後、左右都要有。
xyz 用規格書的尺寸（公尺）。單獨一點誤差大，多半是那一點的尺寸量錯。結果寫進 model.json 的 camera。"""
import json
import math
import os
import sys

import numpy as np


def project(q, X, size):
    az, el, dist, tx, tz, f = q
    a, e = math.radians(az), math.radians(el)
    d = np.array([math.sin(a) * math.cos(e), -math.cos(a) * math.cos(e), math.sin(e)])
    r = np.array([math.cos(a), math.sin(a), 0])
    u = np.cross(d, r)
    t = r * tx + np.array([0, 0, tz])
    p = X - (t + d * dist)
    z = -(p @ d)
    return np.stack([size[0] / 2 + f * (p @ r) / z, size[1] / 2 - f * (p @ u) / z], 1), t


def solve(P, X, size, H):
    best = None
    step = np.array([.01, .01, H * 1e-4, H * 1e-4, H * 1e-4, .1])

    def res(q):  # 距離和焦距幾乎分不開，用很輕的力把距離拉在 5 倍身高附近
        return np.concatenate([(project(q, X, size)[0] - P).ravel(), [math.log(max(q[2], .1) / (H * 5)) * .5]])
    for az in (-40, -15, 0, 15, 40):
        for el in (5, 20, 40):
            q, lam = np.array([az, el, H * 5, 0, H / 2, size[1] * 3.5], float), 1.0
            r = res(q)
            for _ in range(200):
                J = np.stack([(res(q + np.eye(6)[i] * step[i]) - r) / step[i] for i in range(6)], 1)
                A = J.T @ J
                n = q + np.linalg.solve(A + lam * np.diag(np.diag(A) + 1e-9), -J.T @ r)
                r2 = res(n) if n[2] > H and n[5] > 10 else r * 2
                if r2 @ r2 < r @ r:
                    q, r, lam = n, r2, lam * .4
                else:
                    lam *= 3
                    if lam > 1e9:
                        break
            if best is None or r @ r < best[1]:
                best = q, r @ r
    return best[0]


if __name__ == '__main__':
    folder = sys.argv[1]
    with open(sys.argv[2], encoding='utf8') as f:
        D = json.load(f)
    mp = os.path.join(folder, 'model.json')
    with open(mp, encoding='utf8') as f:
        cfg = json.load(f)
    P = np.array([p['px'] for p in D['points']], float)
    X = np.array([p['xyz'] for p in D['points']], float)
    if len(P) < 6:
        sys.exit('至少要 6 個點')
    q = solve(P, X, D['size'], cfg['height'])
    p, t = project(q, X, D['size'])
    e = np.linalg.norm(p - P, axis=1)
    for i, k in enumerate(e):
        print('POINT', D['points'][i].get('name', i), '誤差 %.1f 像素' % k)
    cfg['camera'] = dict(size=D['size'], az=round(q[0], 3), el=round(q[1], 3), dist=round(q[2], 4), target=[round(float(v), 4) for v in t], focal_px=round(q[5], 2))
    with open(mp, 'w', encoding='utf8') as f:
        json.dump(cfg, f, ensure_ascii=False, indent=1)
    print('CAMERA', cfg['camera'], '平均誤差 %.1f 像素' % e.mean())
