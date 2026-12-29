# 生成与导出

## 抽签记录

在仓库根目录运行。输出文件需使用新文件名，省略 `--out` 时直接打印结果。

```sh
python scripts/draw.py list 建筑与城市
python scripts/draw.py mix 粗野主义 图形现实主义 --seed 42 --out mix.json
python scripts/draw.py random --pin 砼核 --size 3 --count 2 --seed 87 --out batch.json
python scripts/draw.py random --scope 建筑与城市 --avoid 未来主义
python scripts/draw.py free --seed 19 --out free.json
```

`--size` 包含固定词。除固定词外，同一批抽签不重复。限定多个范围会取并集。随机种子、候选词顺序和参数相同，抽签结果就相同。批次中的 `draws` 按顺序保存每项的词语和种子。`--text` 可在记录中保存委托原话，预览不读取这个字段。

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
