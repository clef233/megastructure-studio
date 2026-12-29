"""Coordinate primitives and Java structure export. All ranges are inclusive."""
from __future__ import annotations

import gzip
import io
import json
import math
import re
import struct
import sys
from array import array
from collections import defaultdict, deque
from itertools import product
from pathlib import Path
from zipfile import ZIP_STORED, ZipFile, ZipInfo

# The colour table is only for drawing. Block names are retained in the structure.
COLORS = {
    "stone": "858582", "smooth_stone": "aba9a1", "stone_bricks": "838483",
    "polished_andesite": "999b96", "andesite": "888a89", "light_gray_concrete": "a7a79e",
    "white_concrete": "e0e1db", "white_terracotta": "cda896", "terracotta": "9d5743",
    "deepslate_tiles": "42434a", "polished_deepslate": "505359", "oxeye_daisy": "f8ecda",
    "smooth_quartz": "f3efe5", "cut_sandstone": "d9c68e", "black_concrete": "292834",
    "glass": "abc9cc", "red_concrete": "a33728", "copper_block": "bf6f4b",
    "oxidized_copper": "539485", "weathered_copper": "71998b", "iron_block": "c7c7c1",
    "prismarine": "70a69b", "gold_block": "efc347", "gray_concrete": "53565b",
    "warped_planks": "487b75", "oak_planks": "bc9760", "spruce_planks": "856039",
    "sea_lantern": "d7ffff", "shroomlight": "ffac55", "glowstone": "ffd387",
    "ochre_froglight": "ffeaac", "bookshelf": "ac8054", "moss_block": "71844e",
    "grass_block": "829259", "azalea_leaves": "6a8744", "water": "548dae",
}
LIGHT = {"shroomlight", "glowstone", "sea_lantern", "ochre_froglight",
         "verdant_froglight", "pearlescent_froglight", "light", "lava"}


def xyz(point):
    if not isinstance(point, (tuple, list)) or len(point) != 3 or any(type(n) is not int for n in point):
        raise ValueError(f"请用三个整数表示位置，收到 {point!r}")
    return tuple(point)


def block_name(name):
    if not isinstance(name, str):
        raise ValueError("方块名应是字符串。")
    if ":" not in name:
        name = "minecraft:" + name
    if not re.fullmatch(r"[a-z0-9._-]+:[a-z0-9._/-]+", name) or len(name) > 255:
        raise ValueError(f"请使用不带方块状态的注册名，收到 {name!r}")
    return name


class Scene:
    def __init__(self, title="Studio", seed=None):
        self.title = str(title)
        self.seed = seed
        self.blocks = {}
        self.colors = {}
        self.views = []
        self.marks = {}

    def paint(self, block, color):
        value = color.removeprefix("#")
        if not re.fullmatch(r"[\da-fA-F]{6}", value):
            raise ValueError(f"颜色 {color} 应为六位十六进制数。")
        self.colors[block_name(block)] = value

    def box(self, a, b, block):
        name = block_name(block)
        spans = [range(min(i, j), max(i, j) + 1) for i, j in zip(xyz(a), xyz(b))]
        if name == "minecraft:air":
            for p in product(*spans):
                self.blocks.pop(p, None)
        else:
            for p in product(*spans):
                self.blocks[p] = name

    def put(self, p, block):
        self.box(p, p, block)

    def cut(self, a, b):
        self.box(a, b, "air")

    def view(self, label, feet, yaw=0, pitch=0):
        if not all(math.isfinite(n) for n in (yaw, pitch)):
            raise ValueError("角度必须为有限数。")
        self.views.append([str(label), *xyz(feet), yaw, pitch])

    def mark(self, label, feet):
        if label in self.marks:
            raise ValueError(f"重复的检查点 {label}")
        self.marks[label] = xyz(feet)

    def join(self, other, offset=(0, 0, 0), *, prefix="", yaw=0):
        """Place a district, rotating both its viewpoints and points about Y."""
        if yaw not in (0, 90, 180, 270) or self is other:
            raise ValueError("请传入独立场景，旋转角度可选 0、90、180、270。")
        a, b, c = xyz(offset)

        def at(p):
            x, y, z = p
            for _ in range(yaw // 90):
                x, z = -z, x
            return (x+a, y+b, z+c)

        for name in other.marks:
            if prefix + name in self.marks:
                raise ValueError(f"重复的检查点 {prefix + name}")
        self.colors.update(other.colors)
        self.blocks.update((at(p), v) for p, v in other.blocks.items())
        for name, p in other.marks.items():
            self.mark(prefix + name, at(p))
        for label, x, y, z, heading, pitch in other.views:
            self.view(prefix + label, at((x, y, z)), heading - yaw, pitch)

    def walk(self):
        """Shortest four-way paths between marked feet positions, full cubes only."""
        if not self.marks:
            return {}
        solid = self.blocks

        def stand(p):
            x, y, z = p
            return (x, y-1, z) in solid and p not in solid and (x, y+1, z) not in solid

        start = next(iter(self.marks.values()))
        dist = {start: 0} if stand(start) else {}
        todo = deque(dist)
        goals = set(self.marks.values()) - set(dist)
        while todo and goals:
            x, y, z = p = todo.popleft()
            for i, k in ((x+1, z), (x-1, z), (x, z+1), (x, z-1)):
                for h in (y, y+1, y-1):
                    q = (i, h, k)
                    if q in dist or not stand(q):
                        continue
                    if h > y and (x, y+2, z) in solid or h < y and (i, y+1, k) in solid:
                        continue
                    goals.discard(q)
                    dist[q] = dist[p] + 1
                    todo.append(q)
        return {label: dist.get(pos) for label, pos in self.marks.items()}

    def bounds(self):
        if not self.blocks:
            raise ValueError("场景中没有方块。")
        lo = [min(p[i] for p in self.blocks) for i in range(3)]
        size = [max(p[i] for p in self.blocks) - lo[i] + 1 for i in range(3)]
        return lo, size

    def geometry(self):
        """Merge coplanar faces. Stream order is d, v, u, width, height, face:material."""
        origin, size = self.bounds()
        names = sorted(set(self.blocks.values()))
        if len(names) > 255 or max(size) > 65535:
            raise ValueError("预览支持 255 种材质，各轴长度不超过 65535 格。")
        palette = ["00000000"]
        indices = {}
        transparent = set()
        for name in names:
            simple = name.split(":")[1]
            rgb = self.colors.get(name, COLORS.get(simple, "9d9c97"))
            tag = 1 if simple in LIGHT else 2 if simple.endswith("glass") else 3 if simple == "water" else 0
            indices[name] = len(palette)
            palette.append(rgb + f"{tag:02x}")
            if tag in (2, 3):
                transparent.add(name)

        streams = [array("H") for _ in range(6)]
        for face in range(6):
            axis, plus = divmod(face, 2)
            u, v = (axis+1) % 3, (axis+2) % 3
            groups = defaultdict(set)
            for p, block in self.blocks.items():
                neighbour = list(p)
                neighbour[axis] += 2*plus-1
                other = self.blocks.get(tuple(neighbour))
                if other is not None and (other not in transparent or other == block):
                    continue
                d = p[axis] - origin[axis] + plus
                groups[d, indices[block]].add((p[v]-origin[v], p[u]-origin[u]))
            for (plane, material), pixels in sorted(groups.items()):
                for pos in sorted(pixels):
                    if pos not in pixels:
                        continue
                    y, x = pos
                    a, b = x+1, y+1
                    while (y, a) in pixels:
                        a += 1
                    while all((b, i) in pixels for i in range(x, a)):
                        b += 1
                    for j in range(y, b):
                        for i in range(x, a):
                            pixels.remove((j, i))
                    for stream, num in zip(streams, (plane, y, x, a-x, b-y, face*256+material)):
                        stream.append(num)
        if sys.byteorder == "big":
            for stream in streams:
                stream.byteswap()
        payload = gzip.compress(b"".join(s.tobytes() for s in streams), mtime=0)
        meta = dict(title=self.title, seed=self.seed, origin=origin, shape=size,
                    blocks=len(self.blocks), views=self.views, colors=palette)
        return meta, payload

    def structure(self, data_version=3955):
        """Java structure NBT, sparse placement with no entities or block-entity data."""
        origin, shape = self.bounds()
        states = {n: i for i, n in enumerate(sorted(set(self.blocks.values())))}
        stream = io.BytesIO()

        def string(s):
            data = s.encode("ascii")
            return struct.pack(">H", len(data)) + data

        def tag(code, field):
            return bytes([code]) + string(field)

        def nbt_list(field, code, length):
            return tag(9, field) + struct.pack(">Bi", code, length)

        with gzip.GzipFile(fileobj=stream, mode="wb", mtime=0) as gz:
            gz.write(tag(10, "") + tag(3, "DataVersion") + struct.pack(">i", data_version))
            gz.write(nbt_list("size", 3, 3) + struct.pack(">iii", *shape))
            gz.write(nbt_list("palette", 10, len(states)))
            for name in states:
                gz.write(tag(8, "Name") + string(name) + b"\0")
            gz.write(nbt_list("blocks", 10, len(self.blocks)))
            state, pos = tag(3, "state"), nbt_list("pos", 3, 3)
            piece = struct.Struct(">iii")
            pack = struct.Struct(">i").pack
            dest = bytearray()
            ox, oy, oz = origin
            for (x, y, z), name in self.blocks.items():
                dest += state + pack(states[name]) + pos + piece.pack(x-ox, y-oy, z-oz) + b"\0"
                if len(dest) >= 65536:
                    gz.write(dest)
                    dest.clear()
            gz.write(dest + nbt_list("entities", 10, 0) + b"\0")
        return stream.getvalue()

    def datapack(self, path, name):
        if not re.fullmatch("[a-z0-9_]{1,64}", name):
            raise ValueError("结构名请使用 1 至 64 个小写字母、数字或下划线。")
        pack = {"pack": {"pack_format": 48, "description": self.title}}
        payload = self.structure()
        with ZipFile(Path(path), mode="x", compression=ZIP_STORED) as archive:
            archive.writestr(ZipInfo("pack.mcmeta"), json.dumps(pack, ensure_ascii=False).encode())
            archive.writestr(ZipInfo("data/studio/structure/" + name + ".nbt"), payload)


def scene_from(data):
    """Read a data-only drawing with inclusive, ordered edits. Never import user code."""
    obj = Scene(data.get("title", "Studio"), data.get("seed"))
    for name, color in data.get("colors", {}).items():
        obj.paint(name, color)
    for x, y, z, a, b, c, name in data["boxes"]:
        obj.box((x, y, z), (a, b, c), name)
    for view in data.get("views", []):
        label, x, y, z, *angles = view
        obj.view(label, (x, y, z), *angles)
    for label, p in data.get("marks", {}).items():
        obj.mark(label, p)
    return obj
