# Megastructure Studio

用智能体建造 Minecraft 巨构，在浏览器里旋转模型、查看剖面，或从建筑内部开始探索。

[打开 Studio](https://clef233.github.io/megastructure-studio/) · [查看词库](references/lexicon.tsv) · [生成与导出](references/format.md)

## 安装

将本仓库放进 Codex 的技能目录。脚本使用 Python 3.10 及以上版本，只依赖标准库。

```sh
git clone https://github.com/clef233/megastructure-studio.git ~/.codex/skills/megastructure-studio
```

在新会话中输入一句话即可。

```text
$megastructure-studio 把粗野主义和未来主义混合起来，建一座巨构。
$megastructure-studio 随机抽两组词，各建一座，放进同一个 Studio。
$megastructure-studio 这次自由发挥，给我模型和离线预览。
```

词库有 1,280 个词条。抽签脚本负责选词，智能体负责写生成代码。固定种子可以重现抽签结果。要重建同一座建筑，还需要保存生成代码和输入数据。

## 查看作品

[在线示例](https://clef233.github.io/megastructure-studio/)收录了《无人报时》中的 15 座建筑和 4 张游戏截图。直接打开 `docs/index.html` 也能离线浏览。预览需要支持 WebGL 2 和 gzip 解压的现代浏览器。

拖动旋转，右键拖动平移，滚轮缩放。选择“剖面”后可沿三个方向切开模型。进入“内部”后，使用 WASD 移动，Q 和 E 升降，R 回到当前视点。作品只显示已有的抽签记录，没有记录就留空。

## 导出

```sh
python scripts/studio.py tests/sample.json --out result
```

打开 `result/studio.html` 查看模型。`report.json` 记录尺寸、方块数量和检查点之间的通行情况。`build.zip` 包含 Minecraft Java 版 1.21 / 1.21.1 结构模板。这个命令用一份小型测试图纸演示导出流程。

## 许可

代码、文档和词库采用 [MIT 许可](LICENSE)。`docs/` 中展示的《无人报时》模型和游戏截图不在此许可范围内。
