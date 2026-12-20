"""一個指令跑完一關。會自己找 Blender（環境變數 BLENDER > PATH > 常見安裝位置）。
python run.py <模型資料夾> stage <階段> [--color] [--views front,game]   建模＋幾何檢查＋審核圖
python run.py <模型資料夾> low                                         只做低模和檢查，不烘
python run.py <模型資料夾> bake [--res 512]                             低模＋烘焙＋高低模對照
python run.py <模型資料夾> rig  [--no-shots]                            骨架、權重、極限姿勢
python run.py <模型資料夾> anim [動作,…] [--no-shots]                    動作、逐格檢查、連拍
python run.py <模型資料夾> export                                      角色 FBX 匯出並讀回核對
任何檢查不過就以非 0 結束。"""
import glob, json, os, re, shutil, subprocess, sys

HERE = os.path.dirname(os.path.abspath(__file__))


def blender():
    for p in [os.environ.get('BLENDER'), shutil.which('blender'), '/Applications/Blender.app/Contents/MacOS/Blender',
              *sorted(glob.glob(r'C:\Program Files\Blender Foundation\Blender *\blender.exe'), reverse=True)]:
        if p and os.path.isfile(p):
            return p
    sys.exit('找不到 Blender：請把環境變數 BLENDER 設成 blender 執行檔的完整路徑')


def bl(script, folder, *rest, blend=None):
    start = ['--factory-startup'] + ([blend] if blend else [])  # 不載入使用者自己的外掛，各機器結果才一致
    cmd = [blender(), '-b', *start, '--python-exit-code', '1', '-P', os.path.join(HERE, script), '--', folder, *rest]
    p = subprocess.run(cmd, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, encoding='utf8', errors='replace')
    noise = ('Blender ', 'Info:', 'Saved:', 'Time:', 'Fra:', 'Read blend', 'Writing:', 'WARNING', 'render |', 'blendkit', 'Warning:')
    core = lambda x: re.sub(r'^\d+:\d+\.\d+\s+', '', x)  # 5.3 起每行前面有時間戳
    print('\n'.join(x for x in p.stdout.splitlines() if x.strip() and not core(x).startswith(noise)))
    if p.returncode:
        sys.exit(f'{script} 沒過，先修好再往下')


def py(script, *rest):
    if subprocess.run([sys.executable, os.path.join(HERE, script), *rest]).returncode:
        sys.exit(f'{script} 沒過，先修好再往下')


def main():
    if len(sys.argv) < 3:
        sys.exit(__doc__)
    if hasattr(sys.stdout, 'reconfigure'):
        sys.stdout.reconfigure(encoding='utf8', errors='replace')
    folder, step, rest = os.path.abspath(sys.argv[1]), sys.argv[2], sys.argv[3:]
    cfg = json.load(open(os.path.join(folder, 'model.json'), encoding='utf8'))
    out = lambda *q: os.path.join(folder, 'out', *q)
    n = cfg['name']
    if step == 'stage':
        stage, rest = rest[0], rest[1:]
        views = 'front,q45,left,back,right,game'
        if '--views' in rest:
            i = rest.index('--views')
            views = rest[i + 1]
            del rest[i:i + 2]
        elif cfg.get('camera'):
            views = 'match,' + views
        bl('build.py', folder, stage, '--views', views, *rest)
        if views not in ('all', 'none'):
            py('sheet.py', 'review', folder, stage + ('_low' if '--low' in rest else ''), views)
    elif step == 'low':
        bl('bake.py', folder, '--low-only')
    elif step == 'bake':
        bl('bake.py', folder, *rest)
        bl('bake_shots.py', folder, blend=out('game', f'{n}_game.blend'))
        py('sheet.py', 'bake', folder)
    elif step == 'rig':
        bl('rig.py', folder, *rest, blend=out('game', f'{n}_game.blend'))
        py('sheet.py', 'char', folder)
    elif step == 'anim':
        bl('anim.py', folder, *rest, blend=out('char', f'{n}_rig.blend'))
        py('sheet.py', 'char', folder)
    elif step == 'export':
        bl('export_char.py', folder, blend=out('char', f'{n}_anim.blend'))
    else:
        sys.exit(__doc__)


if __name__ == '__main__':
    main()
