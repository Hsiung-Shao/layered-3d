# 角色：建模注意與骨架綁定

## 建模

- **人形不要從零捏。** 用可商用的人體底模改比例，骨架、關節布線都現成。Blender 官方的 Human Base Meshes 是 CC0（`https://download.blender.org/demo/asset-bundles/human-base-meshes/human-base-meshes-bundle-v1.4.1.zip`）。下載前先問使用者，並記下來源與授權。用 `K.base(..., edit=函式)` 改形；`edit` 收到頂點陣列，回傳改過的陣列。
- 石頭人、機械、骷髏這類硬零件角色，直接用一塊塊零件組，綁定最穩。範例：`assets/example_golem/`。
- 站姿：雙腳平行，手臂離身 10–45 度，手肘微彎，手掌朝身體。腋下、胯下要看得到空隙。
- 武器獨立成零件，不要和手融在一起。
- `model.json` 要設 `"cull": false`。

## rig.json

範本在 `assets/templates/rig.json`。關節座標用規格書的尺寸（公尺），只寫左側（+X），右側自動鏡射。骨名照 Unreal Mannequin，方便重定向。

| 鍵 | 意思 |
|---|---|
| `joints` | 18 個關節，缺一不可。放在肢體**中心**，不是皮膚表面 |
| `rigid` | 整件只跟一根骨的硬零件：`"Helmet": "head"`，名稱可用 `*` |
| `skin` | 哪幾件是皮膚。不寫就取面數最多的軟零件 |
| `follow` | 布料跟哪些骨：`"Skirt": ["pelvis", "thigh"]`（骨名開頭） |
| `weapon` | `parts`、`bone`（`weapon_r`／`weapon_l`）、`grip` 握點、`axis` 朝向 |
| `extra_bones` | 額外骨 `{name, head, tail, parent}`，給 `rigid` 的掛件、尾巴節、下顎用 |
| `shoulder_helpers` | 肩膀過渡骨，皮膚角色預設開；硬零件角色設 `false` |
| `poses` | 加測自己的極限姿勢：`"名字": [["骨名", "X", 度], …]` |
| `stretch_ok` | 看過圖、確定可接受被拉長的布 |

權重分法：皮膚用熱力法，算不出來會自動換成封閉替身再算；軟零件抄最近的皮膚；硬零件整件跟骨。每點最多 4 根骨。

## 看姿勢圖

跑完 `run.py M rig`，打開 `out/char/POSES.jpg`，六列：站立、跨步、舉手、蹲、扭轉、揮擊。

| 訊息或現象 | 原因 | 修法 |
|---|---|---|
| 被扯長：背包、頭盔 | 硬物被當布算 | 列進 `rigid` |
| 被扯長：裙子 | 跟到不該跟的骨 | 用 `follow` 指定；大跨步仍拉長、看圖可接受才列 `stretch_ok` |
| 四肢黏住身體 | 建模時手臂貼著側腹 | 回 L1 拉開，重烘。綁定修不好 |
| 手肘、膝蓋塌掉 | 關節放錯位置，或關節布線太少 | 先移關節，再加環 |
| 肩膀凹陷 | 抬手沒有過渡 | 開 `shoulder_helpers` |
| 穿插 | 靜止時沒有、彎了才有 | 看圖：遊戲鏡頭看不到就接受，看得到就修 |

姿勢要看上色圖，腋下反面的黑塊灰模看不到。

## 這套工具沒做的

手指骨、臉部表情、會即時飄動的布、翅膀、四足與多足骨架。需要時先告訴使用者，可用 `extra_bones` 加骨，並在 Blender 手動畫權重。
