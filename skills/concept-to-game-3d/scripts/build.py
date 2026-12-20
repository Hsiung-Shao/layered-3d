"""重建模型、檢查、出預覽圖。
blender -b --factory-startup --python-exit-code 1 -P build.py -- <模型資料夾> <階段> [--views front,game|all|none] [--color] [--low] [--save]
  --low    看低模（同一份階段腳本，用較少分段重建）
  --color 上色預覽用；灰模階段用預設的 Eevee 就好
輸出在 <模型資料夾>/out/<階段>[_low]_<視角>.png。檢查不過會以非 0 結束。"""
import os
import sys

import bpy

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import common as C  # noqa: E402
import mesh_check  # noqa: E402

if __name__ == '__main__':
    a = C.args()
    cfg, last = C.load(a[0]), a[1]
    for o in list(bpy.data.objects):
        bpy.data.objects.remove(o)
    low = '--low' in a
    parts = C.run_stages(cfg, last, low)
    pre = last + ('_low' if low else '')
    v = a[a.index('--views') + 1] if '--views' in a else 'front,q45,left,back,right,game' + (',match' if 'camera' in cfg else '')
    v = list(cfg['views']) + (['match'] if 'camera' in cfg else []) if v == 'all' else [] if v == 'none' else v.split(',')
    bad = mesh_check.check(cfg, parts, low)
    if v:
        C.stage_light()
        C.engine('cycles' if '--color' in a else 'eevee')
        for p in C.shoot(cfg, v, pre):
            print('IMAGE', p)
    if '--save' in a:
        bpy.ops.wm.save_as_mainfile(filepath=os.path.join(cfg['out'], pre + '.blend'))
    print('BUILD_FAILED' if bad else 'BUILD_OK', pre, flush=True)
    if bad:
        sys.exit(1)
