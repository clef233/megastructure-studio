"""Select words for a commission, without prescribing geometry or appearance."""
from __future__ import annotations

import argparse
import csv
import json
import os
import random
import secrets
import sys
from pathlib import Path

from routing import ROUTES, Router, allowed, canonical, categories, key

LEXICON = Path(__file__).resolve().parents[1] / "references" / "lexicon.tsv"
INTRO = (
    "巨构工作室可以建造 Minecraft 巨构，交付离线三维预览和结构数据包。"
    "你可以点名混合、从全库随机抽签、用 MoE 先选少数分组再抽词，或直接自由创作。"
    "两种抽签都能固定关键词、限定范围，也能排除词、分组或整个领域。"
)


def intro(once=False):
    if once:
        home = os.getenv("XDG_STATE_HOME") or os.getenv("LOCALAPPDATA") or Path.home()/".local"/"state"
        flag = Path(home) / "megastructure-studio" / "introduced"
        try:
            flag.parent.mkdir(parents=True, exist_ok=True)
            with flag.open("x", encoding="ascii"):
                pass
        except FileExistsError:
            return ""
        except OSError:
            # Read-only hosts can still use conversation-local onboarding.
            pass
    return INTRO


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


def previous(paths):
    for path in paths:
        data = json.loads(Path(path).read_text(encoding="utf-8-sig"))
        rows = data.get("draws") if isinstance(data, dict) else None
        if not isinstance(rows, list):
            raise ValueError(f"{path} 不是批次记录。")
        for row in rows:
            terms = row.get("terms") if isinstance(row, dict) else None
            if not isinstance(terms, list) or not all(isinstance(t, str) and t.strip() for t in terms):
                raise ValueError(f"{path} 的词条格式有误。")
            yield terms


def select(mode, words=(), *, seed=None, count=1, size=2, scope=(), avoid=(), text="",
           exclude_scope=(), route="auto", domains=None, groups=None, jitter=None,
           query="", history=(), balance=True, trace=False):
    """Use the original flat sampler unless the caller explicitly chooses moe."""
    if mode not in ("mix", "random", "free", "moe"):
        raise ValueError("请选择 mix、random、moe 或 free。")
    if count < 1 or (size != "auto" and (type(size) is not int or size < 1)):
        raise ValueError("批次数和每组词数必须大于零，词数也可选 auto。")
    words = unique(words)
    if mode in ("random", "moe") and len(set(map(canonical, words))) < len(words):
        raise ValueError("固定词中有同一词条的不同写法，请只保留一种。")
    if mode == "mix" and not words:
        raise ValueError("请点名至少一个词。")
    if mode == "free" and words:
        raise ValueError("自由模式不指定词。")
    if mode not in ("random", "moe") and (scope or exclude_scope or avoid or count != 1):
        raise ValueError("批量、限定范围和排除词仅用于抽签。")
    if mode != "moe" and (route != "auto" or domains is not None or groups is not None
                          or jitter is not None or query or history or not balance):
        raise ValueError("路由参数仅用于 moe。")
    if seed is None:
        seed = secrets.randbits(52)
    rng = random.Random(seed)
    result = {"mode": mode, "seed": seed, "request": text, "draws": []}
    if mode in ("mix", "free"):
        result["draws"].append({"seed": seed, "terms": words})
        return result
    if size == "auto":
        if len(words) > 4:
            raise ValueError("自动词数最多包含四个固定词。")
        sizes = [rng.randint(len(words), 4) for _ in range(count)]
    else:
        if size < len(words) or (size == len(words) and count > 1):
            raise ValueError("请给随机抽取留出位置，或改用 mix。")
        sizes = [size] * count
    items = vocabulary()
    candidates = allowed(items, words, scope, exclude_scope, avoid)
    total = sum(map(len, candidates.values()))
    if sum(sizes) - count * len(words) > total:
        raise ValueError(f"范围内只余 {total} 个词，无法完成本次不重复抽取。")
    if mode == "moe":
        if route not in ROUTES:
            raise ValueError("未知路由。")
        if (domains is not None and domains < 1) or (groups is not None and groups < 1):
            raise ValueError("激活数量必须大于零。")
        if history and not balance:
            raise ValueError("使用历史记录时需要开启负载均衡。")
        if domains and groups and domains > groups:
            raise ValueError("分组数量不能小于领域数量。")
        if jitter is not None and not 0 <= jitter <= 1:
            raise ValueError("扰动概率应在 0 到 1 之间。")
        if route in ("manual", "agent"):
            if not scope:
                raise ValueError("指定范围和智能体自选路由需要 --scope。")
            if domains or groups or jitter:
                raise ValueError("此路由只使用指定范围，请移除激活数量和扰动参数。")
        if route == "semantic" and not (query.strip() or words or text.strip()):
            raise ValueError("语义路由需要查询词、委托原文或固定词。")
        router = Router(items, candidates, " ".join([query or text, *words]),
                        previous(history) if balance else (), balance)
    else:
        # Keep the legacy iteration order, including its seeded results.
        pool = [word for batch in candidates.values() for word in batch]
        rng.shuffle(pool)
        offset = 0

    for i, number in enumerate(sizes):
        row = {"seed": seed if i == 0 else rng.getrandbits(52)}
        slots = number - len(words)
        if mode == "moe":
            sample, info = router.draw(random.Random(row["seed"]), words, slots, route=route,
                                       domains=domains, groups=groups,
                                       jitter=.12 if jitter is None else jitter)
            if trace:
                row["routing"] = info
        else:
            sample = pool[offset:offset+slots]
            offset += slots
            if trace:
                row["routing"] = {"route": "random", "pool_size": total-offset+slots}
        row["terms"] = words + sample
        result["draws"].append(row)
    return result


def main(argv=None):
    p = argparse.ArgumentParser(description="点名混合、全库随机、MoE 稀疏抽签或自由创作。")
    subs = p.add_subparsers(dest="mode", required=True)
    subs.add_parser("intro", help="介绍工作室").add_argument("--once", action="store_true")
    for mode in ("mix", "random", "moe", "free", "list"):
        q = subs.add_parser(mode)
        if mode == "list":
            q.add_argument("search", nargs="?", default="")
            q.add_argument("--groups", action="store_true", help="只列领域和分组")
            continue
        if mode == "mix":
            q.add_argument("terms", nargs="+")
        if mode in ("random", "moe"):
            q.add_argument("--pin", dest="terms", action="append", default=[], help="固定词")
            q.add_argument("--scope", action="append", default=[], help="限定领域或分组")
            q.add_argument("--exclude-scope", action="append", default=[], help="排除领域或分组")
            q.add_argument("--avoid", action="append", default=[], help="排除单个词")
            q.add_argument("--count", type=int, default=1, help="批次中的抽签次数")
            q.add_argument("--size", default="2", help="含固定词的总数，auto 表示 0 到 4")
            q.add_argument("--trace", action="store_true", help="附加候选数量和路由记录")
        if mode == "moe":
            q.add_argument("--route", choices=ROUTES, default="auto")
            q.add_argument("--query", default="", help="在本地匹配词表，查询内容不写入记录")
            q.add_argument("--domains", type=int, help="激活领域数")
            q.add_argument("--groups", type=int, help="激活分组数")
            q.add_argument("--jitter", type=float, help="替换次要分组的概率，默认 0.12")
            q.add_argument("--history", type=Path, action="append", default=[], help="参考已有抽签文件")
            q.add_argument("--balance", action=argparse.BooleanOptionalAction, default=True)
        q.add_argument("--seed", type=int)
        q.add_argument("--text", default="")
        q.add_argument("--out", type=Path)
    args = vars(p.parse_args(argv))
    try:
        if args["mode"] == "intro":
            message = intro(args["once"])
            if message:
                print(message)
            return
        if args["mode"] == "list":
            query = key(args["search"])
            items = vocabulary()
            rows = categories(items) if args["groups"] else items.values()
            for row in rows:
                if any(query in key(s) for s in row):
                    print("\t".join(row))
            return
        if "size" in args and args["size"] != "auto":
            args["size"] = int(args["size"])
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
