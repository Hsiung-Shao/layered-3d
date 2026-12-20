"""烘焙驗收拍照：高模、低模同鏡頭同燈光各拍一張，再由 sheet.py bake 比較。
blender -b <out/game/名字_game.blend> --python-exit-code 1 -P bake_shots.py -- <模型資料夾> [視角,…]"""
import os
import sys

import bpy

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import common as C  # noqa: E402

a = C.args()
cfg = C.load(a[0])
cfg['transparent'] = True
v = a[1].split(',') if len(a) > 1 else list(cfg['views'])
for f in os.listdir(cfg['out']):  # 清掉上一輪，免得拿舊圖比
    if f.startswith(('bakeH_', 'bakeL_')):
        os.remove(os.path.join(cfg['out'], f))
hi, lo = bpy.data.objects['HighJoined'], bpy.data.objects['SM_' + cfg['name']]
C.stage_light(ground=False)
C.engine('cycles')
for o, pre in ((hi, 'bakeH'), (lo, 'bakeL')):
    hi.hide_render, lo.hide_render = o is not hi, o is not lo
    C.shoot(cfg, v, pre)
print('SHOTS_OK', ','.join(v), flush=True)
