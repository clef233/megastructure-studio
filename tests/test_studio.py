import gzip
import json
from pathlib import Path
import struct
import sys
import tempfile
import unittest
from zipfile import ZipFile

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
from blocks import Scene, scene_from
from draw import select, vocabulary
from studio import entry, page, publish, record


def sample():
    return scene_from(json.loads((ROOT / "tests/sample.json").read_text(encoding="utf8")))


class StudioTest(unittest.TestCase):
    def test_draw(self):
        self.assertGreaterEqual(len(vocabulary()), 1280)
        options = dict(seed=0, count=5, size=4, avoid=["音景"])
        batch = select("random", ["固定词"], **options)
        self.assertEqual(batch, select("random", ["固定词"], **options))
        rest = [word for row in batch["draws"] for word in row["terms"][1:]]
        self.assertEqual(len(set(rest)), 15)
        self.assertNotIn("音景", rest)
        self.assertIsNone(record(select("free", seed=0)))
        self.assertEqual(record(select("mix", ["A", "B"], seed=0)), {"terms": ["A", "B"], "seed": 0})
        with self.assertRaises(ValueError):
            record(batch)

    def test_walk_and_join(self):
        scene = sample()
        self.assertEqual(scene.walk(), {"入口": 0, "出口": 12})
        scene.box((-1, 1, 0), (1, 4, 0), "stone")
        self.assertEqual(scene.walk()["出口"], 18)  # The two exterior paths are still open.
        scene.box((-3, 1, 0), (3, 4, 0), "stone")
        self.assertIsNone(scene.walk()["出口"])
        city = Scene()
        city.join(sample(), (5, 0, 0), prefix="A/", yaw=90)
        self.assertEqual(city.views[0], ["A/入口", -1, 1, 0, -90, 0])
        self.assertEqual(city.walk()["A/出口"], 12)

    def test_projection_and_data(self):
        scene = Scene("one")
        scene.box((-3, 1, 1), (2, 1, 6), "stone")
        meta, mesh = scene.geometry()
        self.assertEqual(len(gzip.decompress(mesh)), 6 * 12)
        self.assertEqual(meta["blocks"], 36)
        self.assertEqual(meta["origin"], [-3, 1, 1])
        self.assertEqual(page([entry(meta, mesh)]).count('"record":null'), 1)
        private = select("mix", ["</script>"], seed=4, text="private request")
        output = page([entry(meta, mesh, private)])
        self.assertNotIn("private request", output)
        self.assertIn(r"\u003c/script>", output)

    def test_export(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "artifacts"
            report = publish(sample(), path, name="test")
            self.assertEqual(report["unreachable"], [])
            self.assertEqual(report["size"], [7, 6, 13])
            self.assertTrue((path / "studio.html").is_file())
            with ZipFile(path / "test.zip") as archive:
                self.assertEqual(json.loads(archive.read("pack.mcmeta"))["pack"]["pack_format"], 48)
                data = gzip.decompress(archive.read("data/studio/structure/test.nbt"))
                self.assertIn(b"DataVersion" + struct.pack(">i", 3955), data)
                self.assertIn(b"blocks\x0a" + struct.pack(">i", report["blocks"]), data)
                self.assertEqual(data.count(b"\x03\x00\x05state"), report["blocks"])
            with self.assertRaises(FileExistsError):
                publish(sample(), path)


if __name__ == "__main__":
    unittest.main()
