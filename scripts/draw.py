"""Select words for a commission. There are no templates or style-to-geometry rules."""
from __future__ import annotations

import argparse
import csv
import json
import random
import secrets
import sys
import unicodedata
from pathlib import Path

LEXICON = Path(__file__).resolve().parents[1] / "references" / "lexicon.tsv"


def key(text):
    return unicodedata.normalize("NFKC", text).strip().casefold()


def vocabulary(path=LEXICON):
    result = {}
    with path.open(encoding="utf-8-sig", newline="") as stream:
        rows = csv.reader(stream, delimiter="\t")
        if next(rows, []) != ["领域", "分组", "词条"]:
            raise ValueError("词表应有三列，分别为领域、分组和词条。")
        for line, row in enumerate(rows, 2):
            if len(row) != 3 or any(not field.strip() for field in row):
                raise ValueError(f"第 {line} 行缺少字段。")
            domain, group, words = row
            for word in words.split("、"):
                name = key(word)
                if not name or name in result:
                    raise ValueError(f"第 {line} 行包含空词条或重复词条 {word!r}。")
                result[name] = (word.strip(), domain, group)
    return result


def unique(words):
    names = {}
    for w in words:
        if not key(w):
            raise ValueError("关键词不能为空。")
        names.setdefault(key(w), w.strip())
    return list(names.values())


def select(mode, words=(), *, seed=None, count=1, size=2, scope=(), avoid=(), text=""):
    """In random mode size includes pinned words. Draw without replacement per batch."""
    if mode not in ("mix", "random", "free"):
        raise ValueError("请选择 mix、random 或 free。")
    if count < 1 or size < 1:
        raise ValueError("数量必须大于零。")
    words = unique(words)
    if mode == "mix" and not words:
        raise ValueError("请点名至少一个词。")
    if mode == "free" and words:
        raise ValueError("自由模式只保留原话。")
    if mode != "random" and (scope or avoid or count != 1):
        raise ValueError("批量、限定范围和排除词仅用于随机模式。")
    if seed is None:
        seed = secrets.randbits(52)
    rng = random.Random(seed)
    pool = []
    slots = 0
    if mode == "random":
        items = vocabulary()
        wanted = set(map(key, scope))
        unknown = wanted - {key(t) for _, d, g in items.values() for t in (d, g)}
        if unknown:
            raise ValueError("未找到分类 " + "、".join(sorted(unknown)))
        excluded = set(map(key, avoid))
        pins = set(map(key, words))
        if pins & excluded:
            raise ValueError("同一个词不能既指定又排除。")
        slots = size - len(words)
        if slots < 0 or (not slots and count > 1):
            raise ValueError("请给随机抽取留出位置，或改用 mix。")
        pool = [word for k, (word, d, g) in items.items()
                if k not in excluded | pins and (not wanted or key(d) in wanted or key(g) in wanted)]
        if count * slots > len(pool):
            raise ValueError(f"范围内只余 {len(pool)} 个词，无法完成本次不重复抽取。")
        rng.shuffle(pool)
    rows = []
    for i in range(count):
        rows.append({"seed": seed if i == 0 else rng.getrandbits(52),
                     "terms": words + pool[i*slots:(i+1)*slots]})
    return {"mode": mode, "seed": seed, "request": text, "draws": rows}


def main(argv=None):
    p = argparse.ArgumentParser(description="只选词，不规定造型。")
    subs = p.add_subparsers(dest="mode", required=True)
    for mode in ("mix", "random", "free", "list"):
        q = subs.add_parser(mode)
        if mode == "list":
            q.add_argument("search", nargs="?", default="")
            continue
        if mode == "mix":
            q.add_argument("terms", nargs="+")
        if mode == "random":
            q.add_argument("--pin", dest="terms", action="append", default=[])
            q.add_argument("--scope", action="append", default=[])
            q.add_argument("--avoid", action="append", default=[])
            q.add_argument("--count", type=int, default=1)
            q.add_argument("--size", type=int, default=2)
        q.add_argument("--seed", type=int)
        q.add_argument("--text", default="")
        q.add_argument("--out", type=Path)
    args = vars(p.parse_args(argv))
    try:
        if args["mode"] == "list":
            query = key(args["search"])
            data = [row for row in vocabulary().values() if any(query in key(s) for s in row)]
            for word, domain, group in data:
                print(f"{domain}\t{group}\t{word}")
            return
        dest = args.pop("out")
        result = select(words=args.pop("terms", []), **args)
        body = json.dumps(result, ensure_ascii=False, indent=2)
        if dest:
            dest.parent.mkdir(parents=True, exist_ok=True)
            with dest.open("x", encoding="utf-8", newline="\n") as stream:
                stream.write(body + "\n")
        else:
            print(body)
    except (OSError, ValueError) as exc:
        p.error(str(exc))


if __name__ == "__main__":
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    main()
