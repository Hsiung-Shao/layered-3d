---
name: concept-to-game-3d
description: 用 Blender 把概念圖或文字描述做成可直接進遊戲引擎的 3D 模型，從規格、大形、零件、細節、材質、低模烘焙，到角色的骨架綁定與動作，每一關都有自動檢查和審核圖。只要使用者要做遊戲用的塔、建築、道具、武器、怪物、角色，要照概念圖建模、要高模烘低模、要幫模型加骨架或動作、要匯出 Unreal／Unity／Godot，或抱怨模型「像積木、像塑膠、太 AI、不像概念圖」，就用這個 skill，即使沒有提到 Blender 或流程。Concept art to game-ready 3D asset pipeline in Blender (layered modeling, sculpted stone/wood/metal, low-poly baking, rigging, animation, FBX export). 不適用於只要一張算圖、動態圖像或建築視覺化的需求。
---

# 概念圖 → 遊戲 3D 模型

用程式在背景 Blender 逐層建模。每一層都能從頭重建，所以改一個尺寸不必重做；每一關都有檢查和審核圖，所以錯誤不會帶到下一關。

## 一定要守的四件事

1. **一關一停。** 跑完一關，把審核圖給使用者看，等使用者說可以才做下一關。大形錯了，後面的細節全部白做。使用者明確說「一路做完」才可以連續做，但每關的圖仍要自己看過。
2. **圖要真的打開看。** 檢查通過只代表沒有破洞、沒有懸空，不代表好看或像。每次都用看圖工具開啟審核圖，拿概念圖逐項比。自己看得出的毛病先修完再送審。
3. **檢查不過不往下走。** 腳本以非 0 結束就是沒過。不要改門檻讓它過；看過圖確定可以接受的，寫進設定放行（懸浮造型 `floating_ok`、烘焙小差異 `bake_accept`、布料拉伸 `stretch_ok`），附上理由並告訴使用者。
4. **照實說。** 沒跑的步驟、沒驗的引擎、還看得到的瑕疵，都要告訴使用者。

## 準備

- Blender 5.x（在 5.3 開發與測試）、系統 Python 3.10 以上，並有 `pillow`、`numpy`。
- 找不到 Blender 時，把環境變數 `BLENDER` 設成執行檔完整路徑。要安裝或下載任何東西，先問使用者。
- 烘焙會吃滿顯示卡，一次只跑一個。沒有獨立顯示卡也能跑，只是慢。
- 以下 `S` 代表這個 skill 的 `scripts` 資料夾，`M` 代表使用者專案裡的模型資料夾。**模型檔放在使用者的專案，不要寫進 skill 資料夾。**

## 模型資料夾

```
M/
├── SPEC.md       規格書（範本：assets/templates/SPEC_prop.md、SPEC_character.md）
├── model.json    尺寸、面數、鏡頭（說明：references/spec.md）
├── l1.py l2.py l3.py mat.py   大形、零件、細節、材質
├── rig.json anims.py          只有角色需要
└── out/          產出，可隨時刪掉重建
```

動手前先看一個完整範例：物件看 `assets/example_lantern/`，角色看 `assets/example_golem/`。把範例複製到專案跑一次，就能確認環境正常，也知道成品水準長怎樣。

## 流程

| 關 | 做什麼 | 指令 | 過關條件 | 先讀 |
|---|---|---|---|---|
| 0 規格 | 看懂概念圖，寫尺寸、零件表、材質、面數 | 有概念圖時：`python S/fit_camera.py M points.json` | 使用者同意規格 | [spec.md](references/spec.md) |
| 1 大形 L1 | 只做大塊與比例 | `python S/run.py M stage l1` | 剪影對、四側都合理 | [modeling.md](references/modeling.md) |
| 2 零件 L2 | 所有看得到的零件 | `python S/run.py M stage l2` | 零件表逐項打勾、沒有懸空 | 同上 |
| 3 細節 L3 | 削石、裂紋、木紋、錘痕、刻字 | `python S/run.py M stage l3 --views front,q45,game,<特寫>` | 特寫看得出材質，不像塑膠 | 同上 |
| 4 材質 | 顏色、粗糙度、發光 | `python S/run.py M stage mat --color` | 配色與概念圖一致 | [materials.md](references/materials.md) |
| 5 低模 | 同一份腳本重建低模 | `python S/run.py M low` | 面數在預算內、看穿 0 | [baking.md](references/baking.md) |
| 6 烘焙 | 低模＋貼圖＋FBX／GLB | `python S/run.py M bake` | 並排圖看不出差別 | 同上 |
| 7 綁定* | 骨架、權重、極限姿勢 | `python S/run.py M rig` | 六個姿勢都不破 | [character.md](references/character.md) |
| 8 動作* | 待機、走路、攻擊… | `python S/run.py M anim` | 不滑步、不插地、連拍圖順 | [animation.md](references/animation.md) |
| 9 匯出 | 角色：`python S/run.py M export`；物件在第 6 關已匯出 | 見左 | 引擎裡看過 | [engine.md](references/engine.md) |

*只有角色需要。

有概念圖時，L1、L2 都要跑 `python S/compare.py M <階段>` 看同視角疊圖，指令會自動多拍一張 `match`。重疊率只當參考：分數高但側面壞掉的情況很常見，所以同時要看左、背、右。

卡住或畫面怪怪的，先查 [pitfalls.md](references/pitfalls.md)，照「看到什麼 → 原因 → 怎麼修」排。

## 做到「不像 AI」的關鍵

這幾點決定成品水準，優先於增加零件數量：

- **先想清楚它怎麼蓋起來的。** 石頭一塊塊砌、鐵箍箍住木頭、柱子撐住屋頂。每個零件都要有東西撐著或扣著。
- **大中小三層都要有。** 大塊的剪影、中等的零件、小的崩角和裂紋。只有大塊像積木，只有小細節像雜訊。
- **石頭靠削，不靠雜訊。** 質感來自一刀刀切出的利稜、敲鑿面和崩角（`K.sculpt.chisel`）。單用雜訊貼圖會像雲霧或塑膠。
- **細節要集中。** 招牌零件做滿，其他地方留安靜的面。到處都有細節等於沒有重點。
- **顏色要有舊化邏輯。** 稜邊磨亮、縫隙積灰、每塊石頭深淺略不同。`K.stone` 等材質已內建。
- **對稱但不完美。** 亂數會讓每塊略歪；左右完全一樣看起來像複製貼上。

## 送審的說法

每關送審附上：審核圖、和概念圖比過的結果（像的、還不像的）、檢查數字（面數、破洞、誤差）、下一關要做什麼。只問一個問題：這一關可以嗎？

使用者退件時，先用自己的話重述哪裡不對，再改。同一處被退兩次，代表方向錯，改成給 3 個差異很大的方案讓使用者挑，不要繼續微調。
