# 待機、走路、舉錘下砸。角度規則見 scripts/anim.py 開頭。
SPEED = .75      # 公尺／秒，一定要等於遊戲裡的移動速度
READY = {'loc': (0, 0, -.018), 'pelvis': (3, 0, -5), 'spine_01': (4, 0, -2), 'spine_02': (4, 0, -2), 'neck_01': (-3, 0, 4), 'head': (-5, 0, 5),
         'upperarm_l': (-6, -6, 0), 'lowerarm_l': (-20, 0, 0), 'upperarm_r': (-4, 6, 0), 'lowerarm_r': (-18, 0, 0), 'hand_r': (14, 0, 0), 'fl': (.01, -.05, 0), 'fr': (.015, .05, 0)}
HIT = 15


def attack():
    K = [(0, READY),
         (.28, {'loc': (-.012, .03, -.022), 'pelvis': (-3, 0, -12), 'spine_01': (-5, 0, -6), 'spine_02': (-6, 0, -8), 'spine_03': (-5, 0, -8), 'head': (4, 0, 14),
                'upperarm_r': (-112, 18, 0), 'lowerarm_r': (-48, 0, 0), 'hand_r': (-6, 0, 0), 'upperarm_l': (-30, -20, 0), 'lowerarm_l': (-40, 0, 0)}),
         (.38, {'upperarm_r': (-122, 18, 0), 'lowerarm_r': (-56, 0, 0), 'spine_02': (-8, 0, -9)}),
         (HIT / 30, {'loc': (.012, -.035, -.055), 'pelvis': (10, 0, 9), 'spine_01': (12, 0, 6), 'spine_02': (14, 0, 7), 'spine_03': (9, 0, 7), 'head': (-16, 0, -10),
                     'upperarm_r': (-62, 6, 0), 'lowerarm_r': (-8, 0, 0), 'hand_r': (18, 0, 0), 'upperarm_l': (24, -18, 0), 'lowerarm_l': (-34, 0, 0), 'fr': (.015, .05, 16)}),
         (.60, {'loc': (.012, -.037, -.06), 'pelvis': (11, 0, 9), 'upperarm_l': (21, -18, 0)}),
         (.85, {'loc': (0, -.01, -.035), 'pelvis': (6, 0, 0), 'spine_01': (7, 0, 0), 'spine_02': (7, 0, 0), 'spine_03': (3, 0, 0), 'head': (-9, 0, 2), 'upperarm_r': (-26, 10, 0), 'lowerarm_r': (-20, 0, 0), 'upperarm_l': (2, -12, 0), 'fr': (.015, .05, 4)}),
         (1.1, READY)]
    return A.keyed(K, 1.1, {'head': 1, 'lowerarm_l': 1}), dict(loop=True, hit=HIT)


CLIPS = {
    'Idle': lambda: A.idle(READY, 3),
    'Walk': lambda: A.walk(SPEED, T=.8, drop=.03, bob=.010, lean=8, yaw=6, sway=3.5, lift=.045, toeoff=24, arms=16, base={'hand_r': (10, 0, 0), 'upperarm_r': (-6, 6, 0), 'upperarm_l': (-4, -6, 0)}),
    'Attack': attack,
}
