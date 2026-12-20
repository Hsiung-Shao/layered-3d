# layered-3d：概念圖 → 遊戲 3D 模型

[English](README.md) | **繁體中文**

一套給 Claude 用的 skill，加上一組 Blender 腳本。照它做，可以從概念圖或文字描述，做出能直接進 Unreal、Unity、Godot 的模型：

- 物件：塔、建築、道具、武器（高模雕刻 → 低模 → 2K 貼圖）
- 角色：再加骨架綁定、待機／走路／攻擊動作、FBX 匯出

和「直接叫 AI 建模」的差別：模型由腳本逐層重建（大形 → 零件 → 細節 → 材質），每一層都跑幾何檢查、拍審核圖、停下來給人確認；石頭用削的、木頭有紋、金屬有錘痕，所以成品不會像積木或塑膠。

## 安裝

需要 Blender 5.x（在 5.3 測試）與 Python 3.10 以上（`pip install pillow numpy`）。Blender 不在 PATH 時，設定環境變數 `BLENDER` 指向執行檔。

- Claude Code（外掛）：
  ```
  /plugin marketplace add Hsiung-Shao/layered-3d
  /plugin install layered-3d@layered-3d
  ```
- Claude Code（只裝 skill）：把 `skills/concept-to-game-3d` 複製到 `~/.claude/skills/`。
- Claude.ai／桌面版：到 Releases 下載 `concept-to-game-3d.skill` 上傳。

## 先跑範例

```
python skills/concept-to-game-3d/scripts/run.py <範例資料夾> stage mat --color
python skills/concept-to-game-3d/scripts/run.py <範例資料夾> bake
```

- `skills/concept-to-game-3d/assets/example_lantern`：符文石燈，約 3,000 面。
- `skills/concept-to-game-3d/assets/example_golem`：石巨人，含綁定與三個動作，約 6,500 面。

範例請複製到別處再跑，`out/` 會產生在模型資料夾裡。

## 怎麼用

對 Claude 說「照這張概念圖做一個遊戲用的 3D 模型」或「幫這隻怪物加骨架和走路動作」，skill 會帶著它一關一關做，並在每關給你審核圖確認。

## 限制

- 骨架為人形（Unreal Mannequin 骨名）；不含手指、表情、四足、翅膀、即時布料。
- 引擎端只產生檔案並讀回核對，材質與播放需在引擎裡自己確認。
- 烘焙需要顯示卡才快；沒有也能跑。

## 授權

[MIT](LICENSE)。用這套工具做出來的模型屬於做的人，不受此授權限制。

人體底模若使用 Blender 官方 Human Base Meshes，該素材為 CC0，請自行下載並保留來源紀錄。
