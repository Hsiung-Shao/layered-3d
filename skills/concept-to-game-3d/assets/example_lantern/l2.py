# L2 零件：兩圈砌石與石板、燈室四柱與鐵格、鐵箍、鉚釘、屋脊。
K.course('Curb', .462, 0, .100, .12, 11, 'M_Stone', gap=.006, density=1.1)
K.course('Pave', .365, .095, .112, .24, 7, 'M_Stone', gap=.005, start=.3, arc=3)
for i, (x, y) in enumerate(((-1, -1), (1, -1), (1, 1), (-1, 1))):
    K.box(f'Post{i}', (.07, .07, .315), (x * .15, y * .15, .960), 'M_Stone')
for s, rot in enumerate((0, 90, 180, 270)):
    a = math.radians(rot)
    R = lambda x, y: (x * math.cos(a) - y * math.sin(a), x * math.sin(a) + y * math.cos(a))
    for j, x in enumerate((-.037, .037)):
        K.tube(f'Bar{s}{j}', [(*R(x, -.135), .955), (*R(x, -.135), 1.28)], .0085, 'M_Iron', sides=14, low_sides=8)
    K.tube(f'Cross{s}', [(*R(-.125, -.135), 1.115), (*R(.125, -.135), 1.115)], .0085, 'M_Iron', sides=14, low_sides=8)
    K.box(f'Band{s}', (.336 if s % 2 else .296, .02, .045), (*R(0, -.158), .288), 'M_Iron', rot=(0, 0, rot), bv=.0045)      # 對接，不要兩條疊在轉角：共面會烘出黑塊
    for j, x in enumerate((-.115, 0, .115)):      # 鉚釘只在高模，烘到鐵箍上
        M = K.Matrix.Translation((*R(x, -.168), .3105)) @ K.Matrix.Rotation(a, 4, 'Z') @ K.Matrix.Rotation(math.pi / 2, 4, 'X')
        K.lathe(f'Rivet{s}{j}', [(0, -.003), (.011, -.003), (.010, .004), (.005, .007), (0, .008)], 'M_Iron', seg=20, host=f'Band{s}', matrix=M)
for i, rot in enumerate((45, 135, 225, 315)):      # 屋脊四條
    a = math.radians(rot)
    K.tube(f'Ridge{i}', [(d * math.cos(a), d * math.sin(a), z) for d, z in ((.445, 1.322), (.28, 1.420), (.12, 1.512))], [.024, .022, .019], 'M_Iron', sides=20, low_sides=10)
