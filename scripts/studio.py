"""Package a drawing and offline preview using the same block data."""
from __future__ import annotations

import argparse
import base64
import html
import json
from pathlib import Path
import re

from blocks import Scene, scene_from

TEMPLATE = Path(__file__).resolve().parents[1] / "assets" / "viewer.html"


def record(row):
    if not row:
        return None
    if "draws" in row:
        if len(row["draws"]) != 1:
            raise ValueError("请从这批抽签中选出对应的那一条。")
        row = row["draws"][0]
    terms = row.get("terms")
    if not terms:
        return None
    if not isinstance(terms, list) or not all(isinstance(t, str) and t.strip() for t in terms):
        raise ValueError("terms 必须是非空字符串组成的列表。")
    return {"terms": terms, "seed": row.get("seed")}


def entry(meta, compressed, draw=None, photos=()):
    # Publish only public display data, never the commission, paths or internal notes.
    item = {k: meta[k] for k in ("title", "origin", "shape", "blocks", "colors")}
    for k in ("views", "unit", "pose", "number"):
        if k in meta:
            item[k] = meta[k]
    item["record"] = record(draw)
    item["photos"] = list(photos)
    item["mesh"] = base64.b64encode(compressed).decode("ascii")
    return item


def page(items, title="Megastructure Studio", repository=""):
    if not items:
        raise ValueError("没有可展示的场景。")
    data = json.dumps({"models": items, "repository": repository}, separators=(",", ":"),
                      ensure_ascii=False, allow_nan=False).replace("<", "\\u003c")
    return TEMPLATE.read_text(encoding="utf8").replace("{{TITLE}}", html.escape(title)).replace(
        "/*DATA*/null", data)


def publish(scene: Scene, directory, *, name="build", draw=None, pack=True):
    out = Path(directory)
    if not re.fullmatch("[a-z0-9_]{1,64}", name):
        raise ValueError("结构名请使用 1 至 64 个小写字母、数字或下划线。")
    if out.exists():
        raise FileExistsError(f"请使用新的输出目录，已有 {out}")
    meta, payload = scene.geometry()
    content = page([entry(meta, payload, draw)], scene.title)
    distances = scene.walk()
    report = {"title": scene.title, "seed": scene.seed, "record": record(draw),
              "origin": meta["origin"], "size": meta["shape"], "blocks": len(scene.blocks),
              "marks": scene.marks, "distance_from_first": distances,
              "unreachable": [k for k, v in distances.items() if v is None],
              "structure": "studio:" + name if pack else None}
    out.mkdir(parents=True, exist_ok=False)
    (out / "studio.html").write_text(content, encoding="utf-8", newline="\n")
    (out / "report.json").write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n",
                                     encoding="utf-8", newline="\n")
    if pack:
        scene.datapack(out / (name + ".zip"), name)
    return report


def main():
    p = argparse.ArgumentParser(description="把方块模型导出为独立 Studio 和 Java 版结构数据包。")
    p.add_argument("source", type=Path)
    p.add_argument("--out", type=Path, required=True)
    p.add_argument("--name", default="build")
    p.add_argument("--preview-only", action="store_true")
    p.add_argument("--draw", type=Path)
    p.add_argument("--index", type=int, help="抽签记录序号，从 1 开始")
    args = p.parse_args()
    try:
        data = json.loads(args.source.read_text(encoding="utf-8-sig"))
        draw = json.loads(args.draw.read_text(encoding="utf-8-sig")) if args.draw else None
        if args.index is not None:
            if not draw or args.index < 1 or args.index > len(draw["draws"]):
                raise ValueError("请指定存在的抽签记录序号。")
            draw = draw["draws"][args.index-1]
        report = publish(scene_from(data), args.out, name=args.name, draw=draw,
                         pack=not args.preview_only)
        print(args.out / "studio.html")
        if report["unreachable"]:
            print("未能从第一个检查点走到 " + "、".join(report["unreachable"]))
    except (OSError, TypeError, ValueError, KeyError, AttributeError) as e:
        p.error(str(e))


if __name__ == "__main__":
    main()
