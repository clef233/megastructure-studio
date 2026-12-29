# 生成与导出

## 抽签记录

在仓库根目录运行。输出文件需使用新文件名，省略 `--out` 时直接打印结果。两种抽签均可不设筛选。`random` 直接对可用词条洗牌，`moe` 先从已有分类中选择候选池。

```sh
python scripts/draw.py intro
python scripts/draw.py list --groups
python scripts/draw.py list 建筑与城市
python scripts/draw.py mix 粗野主义 图形现实主义 --seed 42 --out mix.json
python scripts/draw.py free --seed 19 --out free.json
python scripts/draw.py random --pin 砼核 --size 3 --count 2 --seed 87 --out batch.json
python scripts/draw.py random --scope 建筑与城市 --avoid 未来主义 --exclude-scope 城市想象
python scripts/draw.py moe --route random --domains 3 --groups 5 --seed 42 --trace
python scripts/draw.py moe --route semantic --query "海边的旧车站" --size 2
python scripts/draw.py moe --route near --pin 砼核 --avoid 梦核 --jitter 0
python scripts/draw.py moe --route far --exclude-scope 历史建筑 --history batch.json
python scripts/draw.py moe --route manual --scope 东方艺术 --scope 几何与曲面
python scripts/draw.py moe --route auto --size auto --count 8 --no-balance
```

### 两种抽签共用的参数

| 参数 | 作用 |
| --- | --- |
| `--size` | 每组总词数，含固定词，默认 2。选择 `auto` 时每组在固定词数量与 4 之间随机取值，没有固定词时允许空签 |
| `--count` | 批次中的抽签次数。固定词之外的词在本批次中不重复 |
| `--pin` | 每组都保留的词，也可使用词库外的词 |
| `--scope` | 限定随机候选的领域或分组，多次指定取并集 |
| `--avoid` | 排除一个词，也识别检索别名 |
| `--exclude-scope` | 排除整个领域或分组。范围名称以 `list --groups` 输出为准 |
| `--trace` | 在记录的 `routing` 中附上实际路由和候选数量。MoE 还会记录激活的领域、分组和是否发生扰动 |
| `--seed` | 固定批次种子。复现整批需使用同一版本的脚本、词库、参数和输入记录 |

固定词、限定范围和两种排除参数均可重复使用。先取限定范围，再减去排除项。固定词不受 `--scope` 限制，但与排除项冲突时会报错。范围不足时不会擅自恢复已排除的词。

### MoE 路由

`--route auto` 在 `random`、`near`、`far` 中随机选择。有匹配线索时，`semantic` 也会参与。`moe --route random` 随机激活分组，与 `random` 的全库等概率抽取不同。

- `semantic` 使用 `--query`、固定词或 `--text` 匹配词条、别名和分类。先匹配完整名称，长词优先，再尝试相邻字符。未命中时回到随机分组。匹配在本地完成，不调用外部模型。`--query` 不写入输出，`--text` 会在 `request` 字段保留原话。
- `near` 和 `far` 依据领域归属与分组内用字的重合度估算距离。可用 `--query` 或固定词提供起点。
- `manual` 和 `agent` 均通过 `--scope` 传入已选范围。前者由用户点名，后者由智能体查阅分类后选择。两者都直接使用选中范围，不再随机扩展。
- 其余路由可指定 `--domains` 和 `--groups` 控制激活规模。自动抽取默认最多 3 个领域、5 个分组。语义匹配或剩余范围较小时可能少于指定数量。
- `--jitter` 控制替换一个次要分组的概率，默认 0.12，设为 0 即关闭。扰动不替换明确命中的语义分组，不跨越排除条件。
- 默认按最近六次激活情况为分组降权。用 `--history 文件名` 显式提供历史抽签结果后，较少出现的词有更高的抽取机会，已出现的组合会尽量重抽。可按时间顺序传入多个文件。`--no-balance` 关闭均衡与历史重抽，批内去重仍有效。

`draws` 保存每项的词和种子。Studio 只显示最终词条与种子，不展示路由、查询内容或委托原话。空签留白。

### 首次介绍

`intro` 随时显示简介。智能体第一次使用时运行 `intro --once`，在用户状态目录的 `megastructure-studio/introduced` 创建一个空文件。按顺序使用 `XDG_STATE_HOME`、`LOCALAPPDATA` 或 `~/.local/state`。标记只表示已经介绍过，不保存对话或抽签历史。无法写入时，由智能体在当前对话中避免重复介绍。

## 方块数据

见 [sample.json](../tests/sample.json)。坐标顺序为 X、Y、Z，Y 轴向上。`boxes` 的每项依次给出两个对角点的六个整数坐标和方块名，范围包括两个端点。按顺序写入，后写的覆盖先写的。`air` 可以从图纸中移除方块。导出时省略空位，放置时保留这些位置原有的方块。

`colors` 只影响预览。`views` 每项包含视点名称、脚部坐标、水平角、俯仰角。水平角 0° 看向负 Z，90° 看向负 X，俯仰角为正时向下看。`marks` 记录需要检查的脚部位置，第一项作为起点。

```sh
python scripts/studio.py tests/sample.json --draw batch.json --index 2 --out result --name sample
```

`--index` 从 1 开始。只有一条记录时可以省略。无记录则省略 `--draw` 和 `--index`。只做预览时加 `--preview-only`。

## Python 接口

从项目目录运行自己的生成脚本。将 `scripts` 加入 Python 模块搜索路径，以下示例从仓库根目录运行。

```python
import json
import sys
from pathlib import Path

sys.path.insert(0, "scripts")
from blocks import Scene, scene_from
from studio import entry, page, publish

data = json.loads(Path("tests/sample.json").read_text(encoding="utf-8"))
part = scene_from(data)
scene = Scene("A", seed=42)
scene.join(part, offset=(0, 0, 0), prefix="A/")
scene.join(part, offset=(16, 0, 0), prefix="B/", yaw=90)
report = publish(scene, "out", name="sample")
print(report["unreachable"])

items = [entry(*s.geometry()) for s in (part, scene)]
Path("collection.html").write_text(page(items), encoding="utf-8")
```

- `Scene(title, seed)` 创建空场景。生成脚本自行使用种子，例如 `rng = random.Random(scene.seed)`。
- `box(a, b, block)` 填充范围，`put(p, block)` 放置单个方块，`cut(a, b)` 移除范围内的方块。`paint(block, "#rrggbb")` 指定预览颜色。
- `view(label, feet, yaw=0, pitch=0)` 添加视点，`mark(label, feet)` 添加检查点。
- `join(other, offset, prefix="", yaw=0)` 将另一场景绕原点旋转，再平移。正向 90° 把 (x, z) 变为 (−z, x)。旋转角可选 0、90、180、270。视点和检查点随之移动。重叠位置以最后写入的方块为准。
- `publish(scene, directory, name="build", draw=None, pack=True)` 创建新目录，输出单页预览、报告和可选的数据包。`draw` 接受整份单条记录，或批次中的某个 `draws[i]`。
- `entry(*scene.geometry(), draw=record)` 生成单个展示条目，`page(items)` 返回可离线打开的 HTML。每个条目独立保存自己的记录。

## 验证范围

`walk()` 从首个检查点寻找最短路径，按实心方块估算。每步可向前后左右移动一格，脚下可升降一格，头顶需要足够空间。`null` 代表没有找到通路。梯子、流体、特殊碰撞和载具需要在目标环境中核对。Studio 内部视角允许自由穿行。

每个模型最多 255 种预览材质，单轴最多 65,535 格。场景占用内存随实际写入的方块数增长。大体量工程可以分区导出，或从现有模型直接生成展示条目。

数据包使用格式 48，结构模板位于 `data/studio/structure/`。方块只保存注册名，使用默认状态，不含实体、方块实体或自然生成规则。目标环境需要已注册相应方块。上面的 `sample.zip` 启用后，结构标识为 `studio:sample`。报告的 `origin` 对应模板的最小坐标。
