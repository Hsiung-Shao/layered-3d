"""拼審核圖、比較烘焙前後。需要 pillow、numpy。
python sheet.py review <模型資料夾> <前綴> <視角,…> [--cols 2]   每格大圖加標題，給使用者確認用
python sheet.py bake   <模型資料夾>                              高低模並排，量色差、破洞、黑點、發光遺失
python sheet.py char   <模型資料夾>                              姿勢測試與動作連拍拼圖"""
import json
import os
import sys

import numpy as np
from PIL import Image, ImageDraw, ImageFilter, ImageFont

GREY = (165, 168, 172)


def font(size):
    for p in ('C:/Windows/Fonts/msjh.ttc', '/System/Library/Fonts/PingFang.ttc', '/usr/share/fonts/opentype/noto/NotoSansCJK-Regular.ttc', 'DejaVuSans.ttf'):
        try:
            return ImageFont.truetype(p, size)
        except OSError:
            pass
    return ImageFont.load_default()


def flat(p):
    m = Image.open(p).convert('RGBA')
    g = Image.new('RGB', m.size, GREY)
    g.paste(m, (0, 0), m)
    return g


def fit(im, t):
    k = t / max(im.size)
    im = im.resize((round(im.width * k), round(im.height * k)), Image.LANCZOS)
    o = Image.new('RGB', (t, t), GREY)
    o.paste(im, ((t - im.width) // 2, (t - im.height) // 2))
    return o


def sheet(items, out, cols=2, t=900):
    rows = -(-len(items) // cols)
    o = Image.new('RGB', (cols * (t + 20) - 20, rows * (t + 70)), (28, 28, 28))
    d, f = ImageDraw.Draw(o), font(34)
    for i, (n, im) in enumerate(items):
        x, y = i % cols * (t + 20), i // cols * (t + 70)
        d.text((x + 8, y + 10), n, fill='white', font=f)
        o.paste(fit(im, t), (x, y + 60))
    o.save(out, quality=90)
    print('SHEET', out)


def bake(folder, out):
    V = sorted(f[6:-4] for f in os.listdir(out) if f.startswith('bakeH_') and f.endswith('.png'))
    if not V:
        sys.exit('找不到 bakeH_*.png，先跑 bake_shots.py')
    bad, items = [], []
    with open(os.path.join(folder, 'model.json'), encoding='utf8') as f:
        accept = json.load(f).get('bake_accept', {})  # {視角: 看過圖、可以接受的理由}
    for v in V:
        h, l = (np.asarray(Image.open(os.path.join(out, f'{p}_{v}.png')).convert('RGBA')).astype(float) for p in ('bakeH', 'bakeL'))
        both = (h[..., 3] > 250) & (l[..., 3] > 250)
        e = np.abs(h - l)[..., :3].mean(-1) * both
        n = e.shape[0] // 64 * 64, e.shape[1] // 64 * 64
        g = e[:n[0], :n[1]].reshape(n[0] // 16, 16, n[1] // 16, 16).mean((1, 3))
        y, x = np.unravel_index(g.argmax(), g.shape)
        solid = Image.fromarray(((h[..., 3] > 250) * 255).astype('uint8')).filter(ImageFilter.MinFilter(9))
        hole = int(((np.asarray(solid) > 0) & (l[..., 3] < 40)).sum())  # 輪廓往內縮 4 像素後仍看到背景＝低模少一塊
        black = int((both & (l[..., :3].mean(-1) < 35) & (np.asarray(Image.fromarray(h[..., :3].mean(-1).astype('uint8')).filter(ImageFilter.MinFilter(9))) > 60)).sum())  # 高模附近都不暗、低模卻黑
        mean = e.sum() / max(1, both.sum())
        lit = lambda a: (a[..., 3] > 250) & (a[..., :3].max(-1) > 170) & (np.ptp(a[..., :3], -1) > 80)  # 發光：又亮又飽和
        gh, gl = lit(h), lit(l)
        gh[:12], gh[-12:], gh[:, :12], gh[:, -12:] = False, False, False, False  # 畫面邊緣被切到的發光不算
        miss = gh & ~(np.asarray(Image.fromarray((gl * 255).astype('uint8')).filter(ImageFilter.MaxFilter(7))) > 0)
        c = lambda a: a[:n[0], :n[1]].reshape(n[0] // 64, 64, n[1] // 64, 64).sum((1, 3))  # 64 像素一格：小的眼睛、符文不見也抓得到
        lost = (c(miss) / np.maximum(c(gh), 1) * (c(gh) >= 60)).max()
        print('DIFF %-8s 平均 %.1f，最差小格 %.0f 在 (%d,%d)，破洞 %d，黑點 %d 像素，最多一格發光少 %d%%' % (v, mean, g.max(), x * 16, y * 16, hole, black, 100 * lost))
        if lost > .4:
            bad.append(f'{v}：發光少了 {100 * lost:.0f}%（發光零件太小、太凸被 host 掉，或被蓋住）')
        if v in accept:
            print(f'NOTE {v} 已登記可接受：{accept[v]}')
            black = hole = lost = 0
        if black > 80:
            bad.append(f'{v}：低模有黑點 {black} 像素（多半是法線或 AO 烘壞）')
        if hole > 30:
            bad.append(f'{v}：低模透光 {hole} 像素')
        if mean > 14:
            bad.append(f'{v}：平均色差 {mean:.1f}')
        items += [(f'{v} 高模', flat(os.path.join(out, f'bakeH_{v}.png'))), (f'{v} 低模＋貼圖', flat(os.path.join(out, f'bakeL_{v}.png')))]
    for i in range(0, len(items), 4):
        sheet(items[i:i + 4], os.path.join(out, f'BAKE_{i // 4 + 1}.jpg'))
    with open(os.path.join(folder, 'model.json'), encoding='utf8') as f:
        cfg = json.load(f)
    d = os.path.join(out, 'game')
    with open(os.path.join(d, 'bake.json'), encoding='utf8') as f:
        info = json.load(f)
    sheet([(k, Image.open(os.path.join(d, f"T_{cfg['name']}_{k}.png")).convert('RGB')) for k in ('BC', 'N_GL', 'ORM', 'E')], os.path.join(out, 'BAKE_textures.jpg'))
    if info['miss_percent'] > 3:
        bad.append(f"打不到高模的像素 {info['miss_percent']}%：{info['miss_parts']}")
    print('BAKE_CHECK', '不通過' if bad else '通過', bad, '（最差小格請放大看，數字只告訴你先看哪裡）')
    return bad


def char(out):
    """姿勢一列一個；動作每個一張，橫向是時間。"""
    d = os.path.join(out, 'char')
    S = {}
    for f in sorted(os.listdir(d)):
        if f.endswith('.png') and f.startswith(('pose_', 'film_')):
            k, *q = f[:-4].split('_')
            row, col = ('_'.join(q[:-1]), q[-1]) if k == 'pose' else (q[-1], int(q[-2]))
            S.setdefault('POSES' if k == 'pose' else 'ANIM_' + '_'.join(q[:-2]), {}).setdefault(row, {})[col] = os.path.join(d, f)
    for name, rows in S.items():
        cols = sorted({c for r in rows.values() for c in r})
        t = 420 if name == 'POSES' else 330
        o = Image.new('RGB', (t * len(cols) + 130, t * len(rows)), (28, 28, 28))
        w = ImageDraw.Draw(o)
        for j, (r, q) in enumerate(rows.items()):
            w.text((8, j * t + 10), r, fill='white', font=font(24))
            for c, p in q.items():
                o.paste(flat(p).resize((t, t), Image.LANCZOS), (130 + cols.index(c) * t, j * t))
        o.save(os.path.join(d, name + '.jpg'), quality=88)
        print('SHEET', os.path.join(d, name + '.jpg'))


if __name__ == '__main__':
    kind, folder = sys.argv[1:3]
    out = os.path.join(folder, 'out')
    if kind == 'char':
        char(out)
        sys.exit()
    if kind == 'bake':
        sys.exit(1 if bake(folder, out) else 0)
    pre, v = sys.argv[3:5]
    cols = int(sys.argv[sys.argv.index('--cols') + 1]) if '--cols' in sys.argv else 2
    with open(os.path.join(folder, 'model.json'), encoding='utf8') as f:
        cfg = json.load(f)
    it = [(n, flat(os.path.join(out, f'{pre}_{n}.png'))) for n in v.split(',')]
    c = cfg.get('concept') and os.path.join(folder, cfg['concept'])
    if c and os.path.exists(c):
        it.insert(0, ('概念圖', Image.open(c).convert('RGB')))
    sheet(it, os.path.join(out, f'REVIEW_{pre}.jpg'), cols)
