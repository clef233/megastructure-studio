"""Sparse routing over the local two-level taxonomy. No model, network or design rules."""
from __future__ import annotations

import unicodedata
from collections import Counter, defaultdict
from functools import lru_cache
from pathlib import Path

ROUTES = ("auto", "random", "semantic", "near", "far", "manual", "agent")


def key(text):
    return unicodedata.normalize("NFKC", text).strip().casefold()


def categories(items):
    return list(dict.fromkeys((d, g) for _, d, g in items.values()))


@lru_cache(maxsize=1)
def aliases():
    path = Path(__file__).resolve().parents[1] / "references" / "aliases.tsv"
    table = {}
    for line in path.read_text(encoding="utf-8-sig").splitlines()[1:]:
        target, names = line.split("\t")
        for name in names.split("、"):
            if not key(name) or key(name) in table:
                raise ValueError(f"空白或重复的检索别名 {name}")
            table[key(name)] = key(target)
    return table


def canonical(word):
    return aliases().get(key(word), key(word))


def allowed(items, pins, scope, exclude_scope, avoid):
    wanted, banned = set(map(key, scope)), set(map(key, exclude_scope))
    unknown = (wanted | banned) - {key(s) for pair in categories(items) for s in pair}
    if unknown:
        raise ValueError("未找到分类 " + "、".join(sorted(unknown)))
    fixed, excluded = set(map(canonical, pins)), set(map(canonical, avoid))
    if fixed & excluded:
        raise ValueError("同一个词不能既指定又排除。")
    groups = defaultdict(list)
    for name, (word, domain, group) in items.items():
        labels = {key(domain), key(group)}
        if labels & banned:
            if name in fixed:
                raise ValueError(f"固定词「{word}」属于已排除的分类。")
            continue
        if name not in fixed and name not in excluded and (not wanted or labels & wanted):
            groups[domain, group].append(word)
    return dict(groups)


def grams(s):
    return {s[i:i+2] for i in range(len(s)-1)}


def relevance(items, text):
    """Use longest non-overlapping names first, then informative character pairs."""
    query = key(text)
    if not query:
        return {}
    labels = set(items) | {key(s) for pair in categories(items) for s in pair}
    matches = {}
    # A longer name consumes its span, so 超现实主义 cannot also match 现实主义.
    for label in sorted(labels | aliases().keys(), key=lambda s: (-len(s), s)):
        if label in query:
            matches[canonical(label)] = 1.
            query = query.replace(label, " ")
    if matches:
        return matches
    useful = grams(query) - {"主义", "建筑", "设计", "空间", "城市", "美学", "风格", "艺术"}
    for label in labels:
        parts = grams(label)
        if parts & useful:
            matches[label] = len(parts & useful) / len(parts)
    return matches


class Router:
    def __init__(self, items, groups, query, history, balance):
        self.groups = groups
        self.balance = balance
        self.used = Counter()
        self.recent = []
        self.combinations = set()
        self.owners = {name: (d, g) for name, (_, d, g) in items.items()}
        for row in history:
            self.remember(row)
        self.weights = {}
        self.features = {}
        self.matches = relevance(items, query)
        labels = defaultdict(list)
        for word, domain, group in items.values():
            if (domain, group) in groups:
                labels[domain, group].append(word)
        for pair, words in labels.items():
            self.features[pair] = set("".join((*pair, *words)))
            self.weights[pair] = max(self.matches.get(key(s), 0) for s in (*pair, *words))

    def remember(self, words):
        names = frozenset(map(canonical, words))
        self.combinations.add(names)
        self.used.update(names)
        self.recent.append({self.owners[n] for n in names if n in self.owners})
        self.recent = self.recent[-6:]

    def distance(self, left, right):
        if left == right:
            return 0
        a, b = self.features[left], self.features[right]
        return (1 if left[0] == right[0] else 2) - len(a & b) / max(1, len(a | b))

    def activate(self, rng, route, slots, domains, groups, jitter):
        live = [p for p, words in self.groups.items() if words]
        by_domain = defaultdict(list)
        for pair in live:
            by_domain[pair[0]].append(pair)
        match = max(self.weights[p] for p in live)
        if route == "auto":
            route = rng.choice(["random", "near", "far"] + (["semantic"] if match else []))
        if route == "semantic" and not match:
            route = "random"
        # Manual and agent routes take the specified categories as the entire gate.
        if route in ("manual", "agent"):
            return route, live, False

        # A tight scope or a depleted batch may offer fewer groups.
        k = min(len(live), groups or rng.randint(2, 5))
        max_d = min(len(by_domain), domains or 3, groups or len(live))
        min_d = min(max_d, -(-k // max(map(len, by_domain.values())))) if groups else 1
        hits = [p for p in live if self.weights[p] == match] if match else []
        if route == "semantic":
            k = groups or min(5, len(hits))
            d = domains or min(k, len({p[0] for p in hits}))
        elif route == "near":
            d = domains or min_d
        elif route == "far":
            d = domains or max_d
        else:
            d = domains or rng.randint(min_d, max_d)
        d = min(d, max_d)
        k = max(k, d)
        cooling = Counter()
        if self.balance:
            for i, row in enumerate(self.recent, 1):
                for p in row:
                    cooling[p] += i / len(self.recent)

        def weight(p):
            return 1 / (1 + 1.5 * cooling[p])

        def choose(candidates, selected):
            if route != "random" and (not selected or route == "semantic"):
                top = max(self.weights[p] for p in candidates)
                if top:
                    candidates = [p for p in candidates if self.weights[p] == top]
            elif selected and route in ("near", "far"):
                def separation(p):
                    return min(self.distance(p, prev) for prev in selected)
                # Rank a shortlist instead of always choosing the same extreme pair.
                ranked = sorted(candidates, key=separation, reverse=route == "far")
                candidates = ranked[:max(2, len(ranked)//2)]
            return rng.choices(candidates, [weight(p) for p in candidates])[0]

        active = []
        chosen = set()
        for _ in range(d):
            options = [p for p in live if p[0] not in chosen]
            if route == "random" or (not active and not match):
                # Sample domains first so that a larger family gets no extra votes.
                candidates = list(dict.fromkeys(p[0] for p in options))
                scores = [sum(map(weight, by_domain[x])) / len(by_domain[x]) for x in candidates]
                domain = rng.choices(candidates, scores)[0]
                options = by_domain[domain]
            pick = choose(options, active)
            active.append(pick)
            chosen.add(pick[0])
        eligible = [p for p in live if p[0] in chosen]
        while len(active) < min(k, len(eligible)):
            active.append(choose([p for p in eligible if p not in active], active))

        # Replace one secondary group only. Respect every limit, including explicit scopes.
        changed = False
        protected = route == "semantic" and self.weights[active[-1]] > 0
        if jitter and len(active) > 1 and not protected and rng.random() < jitter:
            rest = {p[0] for p in active[:-1]}
            options = [p for p in live if p not in active and len(rest | {p[0]}) == d]
            if options:
                active[-1] = rng.choice(options)
                changed = True
        capacity = sum(len(self.groups[p]) for p in active)
        if capacity < slots:
            # Near the end of a batch, a live group may hold only one unused word.
            # Find a sufficient subset without exceeding either explicit cap.
            active = self.fit(by_domain, slots, max_d, groups or max(5, max_d))
            changed = False
        return route, active, changed

    def fit(self, by_domain, slots, domains, groups):
        """Best remaining capacity for each (domain count, group count) under hard caps."""
        states = {(0, 0): (0, [])}
        for family in by_domain.values():
            ranked = sorted(family, key=lambda p: -len(self.groups[p]))
            for (d, k), (capacity, path) in list(states.items()):
                if d >= domains:
                    continue
                for i, pair in enumerate(ranked[:groups-k], 1):
                    capacity += len(self.groups[pair])
                    if capacity >= slots:
                        return path + ranked[:i]
                    idx = d+1, k+i
                    if idx not in states or states[idx][0] < capacity:
                        states[idx] = capacity, path + ranked[:i]
        raise ValueError("激活范围内的剩余词数不足，请增大激活上限或减少每组词数。")

    def draw(self, rng, fixed, slots, *, route, domains, groups, jitter):
        if not slots:
            return [], {"route": "none", "domains": [], "groups": [], "pool_size": 0, "jitter": False}
        actual, active, changed = self.activate(rng, route, slots, domains, groups, jitter)
        pool = {p: self.groups[p] for p in active}
        info = {"route": actual, "domains": list(dict.fromkeys(p[0] for p in active)),
                "groups": [p[1] for p in active], "pool_size": sum(map(len, pool.values())),
                "jitter": changed}
        # Use one word per group before revisiting it. Keep distinct domains first for far.
        for _ in range(12 if self.balance else 1):
            sample = []
            remaining = dict(pool)
            while len(sample) < slots:
                available = [p for p in active if remaining[p]]
                if actual not in ("near", "far", "semantic"):
                    rng.shuffle(available)
                for p in available:
                    choices = remaining[p]
                    if actual == "semantic" and any(key(w) in self.matches for w in choices):
                        # A query can select a group, an individual term or both.
                        best = max(self.matches.get(key(w), 0) for w in choices)
                        word = rng.choice([w for w in choices if self.matches.get(key(w)) == best])
                    elif self.balance:
                        word = rng.choices(choices, [1/(1+self.used[key(w)]) for w in choices])[0]
                    else:
                        word = rng.choice(choices)
                    sample.append(word)
                    remaining[p] = [w for w in choices if w != word]
                    if len(sample) == slots:
                        break
            if frozenset(map(canonical, fixed + sample)) not in self.combinations:
                break
        for word in sample:
            self.groups[self.owners[key(word)]].remove(word)
        self.remember(fixed + sample)
        self.recent[-1].update(active)
        return sample, info
