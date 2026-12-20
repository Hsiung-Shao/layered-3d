# L3 細節：削石、裂紋、錘痕、刻紋。
N = {o['part']: o for o in K.COL.objects}
pick = lambda *pre: [o for n, o in N.items() if n.startswith(pre)]
S = K.sculpt
S.chisel(pick('Shaft', 'Tray', 'Eave', 'Roof'), hew=.008, chips=(1, 2), depth=(.004, .009), cell=.055, amp=.003)
S.chisel(pick('Curb', 'Pave'), hew=.0065, chips=(0, 2), cell=.05, amp=.0026, low_tris=110)
S.chisel(pick('Post'), hew=.0045, chips=(0, 1), depth=(.002, .005), cell=.032, amp=.0018, low_tris=110)
S.crack(pick('ShaftLow', 'ShaftTop', 'Tray', 'Roof', 'Curb', 'Pave'), share=.4)
S.hammer(pick('Band', 'Finial', 'Ridge'))


# 柱身正、背面各刻一個原創圖紋：一直兩斜加一短橫。
def stroke(name, rot, x0, z0, x1, z1, w=.016):
    q = math.hypot(x1 - x0, z1 - z0)
    nx, nz = -(z1 - z0) / q * w / 2, (x1 - x0) / q * w / 2
    out = [(x0 + nx, z0 + nz), (x1 + nx, z1 + nz), (x1 - nx, z1 - nz), (x0 - nx, z0 - nz)]
    M = K.Matrix.Rotation(math.radians(rot), 4, 'Z') @ K.Matrix.Translation((0, -.138, .545)) @ K.Matrix.Rotation(-math.atan(.0145 / .40), 4, 'X')      # 柱面往內傾，刀具跟著傾
    return K.obj(name, K.slab(out, .028), 'M_Glow', matrix=M)


if not LOW:
    for s, rot in (('F', 0), ('B', 180)):
        K.carve(N['ShaftMid'], [stroke(f'Cut{s}{i}', rot, *q) for i, q in enumerate(((0, -.145, 0, .145), (0, .135, .06, .07), (0, .045, .06, -.02), (-.045, -.085, .045, -.12)))])
