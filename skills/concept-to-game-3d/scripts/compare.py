"""同視角疊圖：綠線＝概念圖輪廓，紅線＝模型輪廓。需要 pillow、numpy。
python compare.py <模型資料夾> <前綴> [--mask 去背.png] [--crop x0,y0,x1,y1]
--mask 給概念圖的去背圖（白＝物件）；沒給就用四周底色估，背景要單純、沒有落地影子。
--crop 另外輸出該範圍放大、疊同一組格線，用來逐點對臉或招牌零件。
重疊率只當參考：分數高也可能不像，側面壞了更看不出來。"""
import json
import os
import sys

import numpy as np
from PIL import Image, ImageDraw, ImageFilter


def mask_of(im):
    a = np.asarray(im.convert('RGB'), float)
    h, w = a.shape[:2]
    y, x = np.mgrid[:h, :w].astype(float)
    y, x = y / h, x / w
    X = np.stack([np.ones_like(x), x, y, x * y, x * x, y * y], -1)
    e = (x < .06) | (x > .94) | (y < .04)
    bg = np.stack([X @ np.linalg.lstsq(X[e], a[..., k][e], rcond=None)[0] for k in range(3)], -1)
    m = Image.fromarray(((np.abs(a - bg).max(-1) > 16) * 255).astype('uint8')).filter(ImageFilter.MaxFilter(9)).filter(ImageFilter.MinFilter(9))
    o = Image.new('L', (w + 2, h + 2))  # 外圍留一圈，從外面灌色，內部破洞就會補滿
    o.paste(m, (1, 1))
    ImageDraw.floodfill(o, (0, 0), 128)
    return np.asarray(o)[1:-1, 1:-1] != 128


def edges(m):
    k = Image.fromarray((m * 255).astype('uint8'))
    return np.asarray(k.filter(ImageFilter.MaxFilter(3))) != np.asarray(k.filter(ImageFilter.MinFilter(3)))


if __name__ == '__main__':
    a = sys.argv[1:]
    folder, pre = a[:2]
    with open(os.path.join(folder, 'model.json'), encoding='utf8') as f:
        cfg = json.load(f)
    out = os.path.join(folder, 'out')
    m = Image.open(os.path.join(out, f'{pre}_match.png')).convert('RGBA')
    c = Image.open(os.path.join(folder, cfg['concept'])).convert('RGB').resize(m.size, Image.LANCZOS)
    A = np.asarray(Image.open(a[a.index('--mask') + 1]).convert('L').resize(m.size)) > 127 if '--mask' in a else mask_of(c)
    B = np.asarray(m)[..., 3] > 127
    iou = lambda p, q: (p & q).sum() / max(1, (p | q).sum())
    ys = np.where(A.any(1))[0]
    y0, y1 = ys[0], ys[-1] + 1
    print('SILHOUETTE 整體 %.3f' % iou(A, B))
    for i in range(5):
        s = slice(y0 + (y1 - y0) * i // 5, y0 + (y1 - y0) * (i + 1) // 5)
        wa, wb = (np.where(q[s].any(0))[0] for q in (A, B))
        d = (wb[0] - wa[0], wb[-1] - wa[-1]) if len(wa) and len(wb) else (0, 0)
        print('  由上往下第 %d 段 重疊 %.3f，左緣差 %+d、右緣差 %+d 像素（模型減概念圖）' % (i + 1, iou(A[s], B[s]), *d))
    g = Image.new('RGB', m.size, (165, 168, 172))
    g.paste(m, (0, 0), m)
    o = (np.asarray(c) * .55).astype('uint8')
    o[A & ~B] = (o[A & ~B] * .5 + np.array([20, 90, 20])).astype('uint8')
    o[B & ~A] = (o[B & ~A] * .5 + np.array([110, 20, 20])).astype('uint8')
    o[edges(A)], o[edges(B)] = (70, 255, 100), (255, 70, 70)
    t = Image.new('RGB', (m.width * 3, m.height))
    for i, im in enumerate((c, g, Image.fromarray(o))):
        t.paste(im, (i * m.width, 0))
    p = os.path.join(out, f'COMPARE_{pre}.jpg')
    t.save(p, quality=92)
    print('IMAGE', p)
    if '--crop' in a:
        b = tuple(int(v) for v in a[a.index('--crop') + 1].split(','))
        k = 900 / max(b[2] - b[0], b[3] - b[1])
        s = round((b[2] - b[0]) * k), round((b[3] - b[1]) * k)
        t = Image.new('RGB', (s[0] * 2 + 20, s[1]))
        for i, im in enumerate((c, g)):
            q = im.crop(b).resize(s, Image.LANCZOS)
            d = ImageDraw.Draw(q)
            for j in range(1, 10):
                d.line((s[0] * j / 10, 0, s[0] * j / 10, s[1]), fill=(255, 230, 0))
                d.line((0, s[1] * j / 10, s[0], s[1] * j / 10), fill=(255, 230, 0))
            t.paste(q, (i * (s[0] + 20), 0))
        p = os.path.join(out, f'GRID_{pre}.jpg')
        t.save(p, quality=92)
        print('IMAGE', p)
