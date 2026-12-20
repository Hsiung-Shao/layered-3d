# L3 細節：削石、裂紋、木紋、錘痕、胸口圖紋。
N = {o['part']: o for o in K.COL.objects}
pick = lambda *pre: [o for n, o in N.items() if n.startswith(pre)]
S = K.sculpt
S.chisel(pick('Chest', 'Pelvis', 'Head', 'Pad', 'Fore', 'Shin', 'Thigh', 'UpArm', 'Fist', 'Brow'), hew=.006, chips=(0, 2), depth=(.003, .007), cell=.05, amp=.003, low_tris=340)
S.chisel(pick('Foot', 'Toe', 'HammerHead'), hew=.006, chips=(0, 2), cell=.045, amp=.0025, low_tris=260)
S.crack(pick('Chest', 'Pad', 'Fore', 'Shin', 'Thigh', 'Pelvis', 'HammerHead'), share=.5)
S.grain(pick('Haft'), axis=(0, 1, 0))
S.hammer(pick('HammerBand'))
if not LOW:
    def stroke(name, x0, z0, x1, z1, w=.018):
        q = math.hypot(x1 - x0, z1 - z0)
        nx, nz = -(z1 - z0) / q * w / 2, (x1 - x0) / q * w / 2
        return K.obj(name, K.slab([(x0 + nx, z0 + nz), (x1 + nx, z1 + nz), (x1 - nx, z1 - nz), (x0 - nx, z0 - nz)], .075), 'M_Glow', matrix=K.Matrix.Translation((0, -.2, 1.0)))
    K.carve(N['Chest'], [stroke(f'Cut{i}', *q) for i, q in enumerate(((0, -.11, 0, .11), (-.06, .05, 0, .0), (.06, .05, 0, .0), (-.045, -.06, .045, -.06)))])
