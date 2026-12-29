import contextlib
import io
import json
import os
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
from draw import intro, main, select, vocabulary
from routing import ROUTES, aliases, categories, key
from studio import record


class RoutingTest(unittest.TestCase):
    def test_intro(self):
        with tempfile.TemporaryDirectory() as temp, patch.dict(os.environ, XDG_STATE_HOME=temp):
            self.assertTrue(intro())
            self.assertEqual(list(Path(temp).iterdir()), [])
            self.assertEqual(intro(True), intro())
            self.assertEqual(intro(True), "")
            self.assertEqual((Path(temp)/"megastructure-studio"/"introduced").read_bytes(), b"")

    def test_opt_in_and_replay(self):
        self.assertEqual(select("random", seed=42)["draws"][0]["terms"], ["林缘效应", "射影几何"])
        self.assertEqual(select("random", seed=42, trace=True)["draws"][0]["routing"]["pool_size"], 1280)
        opts = dict(seed=4, count=4, size=3, route="random", domains=3, groups=5, trace=True)
        result = select("moe", **opts)
        self.assertEqual(result, select("moe", **opts))
        self.assertEqual(result["draws"][0]["routing"]["pool_size"], 100)
        for row in result["draws"]:
            r = row["routing"]
            self.assertEqual((len(r["domains"]), len(r["groups"])), (3, 5))
            self.assertTrue(all(vocabulary()[key(w)][-1] in r["groups"] for w in row["terms"]))
            self.assertEqual(set(record(row)), {"seed", "terms"})

    def test_scope_and_veto(self):
        for mode in ["moe", "random"]:
            batch = select(mode, ["固定词"], scope=["建筑与城市", "几何与曲面"],
                           exclude_scope=["现代与结构", "计算与组织"], avoid=["巨构主义"],
                           seed=99, size=4, count=8)
            fresh = [w for row in batch["draws"] for w in row["terms"][1:]]
            self.assertEqual(len(set(fresh)), 24)
            vocab = vocabulary()
            for w in fresh:
                _, d, g = vocab[key(w)]
                self.assertEqual(d, "建筑与城市")
                self.assertNotEqual(g, "现代与结构")
                self.assertNotEqual(w, "巨构主义")
            with self.assertRaises(ValueError):
                select(mode, ["砼核"], exclude_scope=["未来与记忆"])
            with self.assertRaises(ValueError):
                select(mode, scope=["东亚营造"], exclude_scope=["历史建筑"])
            with self.assertRaises(ValueError):
                select(mode, scope=["不存在的分组"])

    def test_routes(self):
        for route in ROUTES:
            opts = {"scope": ["东亚营造"]} if route in ("manual", "agent") else {}
            row = select("moe", route=route, seed=172, trace=True, query="中国古典园林",
                         jitter=0, **opts)["draws"][0]
            info = row["routing"]
            self.assertNotIn("routing", record(row))
            if route in ("manual", "agent"):
                self.assertEqual(info["groups"], ["东亚营造"])
            if route in ("near", "semantic", "far"):
                self.assertEqual(info["groups"][0], "东亚营造")
            if route == "near":
                self.assertEqual(len(info["domains"]), 1)
            if route == "far":
                self.assertGreaterEqual(len(info["domains"]), 2)

    def test_history_and_query(self):
        with tempfile.TemporaryDirectory() as temp:
            p = Path(temp)/"draw.json"
            opts = dict(seed=7, route="manual", scope=["几何与曲面"])
            old = select("moe", **opts)
            p.write_text(json.dumps(old), encoding="utf8")
            new = select("moe", **opts, history=[p])
            self.assertNotEqual(set(old["draws"][0]["terms"]), set(new["draws"][0]["terms"]))
            self.assertEqual(json.loads(p.read_text(encoding="utf8")), old)
        output = io.StringIO()
        with contextlib.redirect_stdout(output):
            main(["moe", "--route", "semantic", "--query", "私有委托 中国古典园林", "--seed", "0"])
        result = json.loads(output.getvalue())
        self.assertEqual(set(result["draws"][0]), {"seed", "terms"})
        self.assertNotIn("私有委托", output.getvalue())

    def test_match_and_aliases(self):
        vocab = vocabulary()
        labels = set(vocab) | {key(x) for pair in categories(vocab) for x in pair}
        self.assertFalse(set(aliases().values()) - labels)
        cases = {"阀限空间": "阈限空间", "像一个旧车站": "铁路车站",
                 "海边": "海岸地貌", "超现实主义": "超现实主义",
                 "brutalism": "粗野主义", "Bauhaus": "包豪斯"}
        for query, expected in cases.items():
            row = select("moe", query=query, route="semantic", seed=8, size=1)["draws"][0]
            self.assertEqual(row["terms"], [expected])
        for mode in ("random", "moe"):
            with self.assertRaises(ValueError):
                select(mode, ["粗野主义"], avoid=["Brutalism"])
            with self.assertRaises(ValueError):
                select(mode, ["后室"], exclude_scope=["阈限与记忆"])

    def test_batch_edges(self):
        batch = select("moe", seed=0, count=640, size=2)
        self.assertEqual(len(set(w for row in batch["draws"] for w in row["terms"])), 1280)
        batch = select("moe", seed=2, count=50, size="auto")
        self.assertEqual(set(len(row["terms"]) for row in batch["draws"]), set(range(5)))
        with self.assertRaises(ValueError):
            select("moe", domains=1, groups=1, size=21, seed=8)
        with self.assertRaises(ValueError):
            select("moe", route="agent")
        with self.assertRaises(ValueError):
            select("moe", jitter=1.5)
        with self.assertRaises(ValueError):
            select("moe", route="semantic")
        row = select("moe", seed=1, groups=2, domains=2, trace=True, jitter=1)["draws"][0]
        self.assertTrue(row["routing"]["jitter"])


if __name__ == "__main__":
    unittest.main()
