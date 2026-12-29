import json
import os
import sys
import tempfile
import unittest
import zipfile
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "app"), str(ROOT / "android/python")]
import cutoff
import desk_runner
from bot import clock
from bot import run as running
from bot.run import Lapse, Run

PNG = b"\x89PNG\r\n\x1a\n"


def screen(value=0, text="目標"):
    image = np.random.default_rng(value).integers(0, 255, (72, 156, 3), np.uint8)
    line = SimpleNamespace(text=text, x1=1, y1=2, x2=30, y2=12, score=.9)
    layout = SimpleNamespace(name="touch", w=1560, left=64, right=64, zoom=1, sure=True, votes=0)
    return SimpleNamespace(image=image, texts=[line], layout=layout)


class RecordTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.folder = Path(folder.name)
        self.time = 1000.0
        patcher = patch.object(clock, "now", lambda: self.time)
        patcher.start()
        self.addCleanup(patcher.stop)

    def names(self, path):
        with zipfile.ZipFile(path) as z:
            return z.namelist()

    def test_lapse_covers_the_whole_run_with_a_limited_number_of_files(self):
        lapse = Lapse(self.folder / "lapse", most=8, gap=6)
        for second in range(0, 600, 2):
            lapse.add(float(second), screen(second).image)
        files = sorted((self.folder / "lapse").glob("*.png"))
        self.assertLess(len(files), 8)
        self.assertEqual([stamp for stamp, _ in lapse.shots], [float(f.stem) for f in files])
        stamps = [stamp for stamp, _ in lapse.shots]
        self.assertEqual(stamps[0], 0)
        self.assertGreater(stamps[-1], 450)
        self.assertTrue(all(b - a >= 6 for a, b in zip(stamps, stamps[1:])))
        self.assertTrue(all(picture.startswith(PNG) for _, picture in lapse.pictures()))
        files[0].unlink()                                      # 檔案被清掉也不會出錯
        self.assertEqual(len(lapse.pictures()), len(files) - 1)

    def test_a_new_run_removes_the_old_pictures(self):
        Lapse(self.folder).add(0.0, screen().image)
        self.assertEqual(len(list(self.folder.glob("*.png"))), 1)
        Lapse(self.folder)
        self.assertEqual(list(self.folder.glob("*.png")), [])

    def test_no_space_left_does_not_stop_the_run(self):
        lapse = Lapse(self.folder / "lapse")
        with patch.object(Path, "write_bytes", side_effect=OSError("沒有空間")):
            lapse.add(0.0, screen().image)
        self.assertEqual(lapse.shots, [])

    def test_files_that_cannot_be_deleted_do_not_stop_anything(self):

        Lapse(self.folder / "lapse").add(999.0, screen().image)
        with patch.object(Path, "unlink", side_effect=PermissionError("刪不掉")):
            run = Run(say=lambda text: None, lapse=self.folder / "lapse")
            run.lapse.most = 4
            for second in range(0, 120, 6):
                self.time = 1000.0 + second
                run.seen(screen(second))
            self.assertLess(len(run.lapse.shots), 4)
            first = run.report(self.folder, "第一次")
            with patch.object(running.time, "strftime", lambda _: "20300101-000001"):
                second = run.report(self.folder, "第二次")
        self.assertNotEqual(first, second)
        kept = [n for n in self.names(second) if n.startswith("lapse/")]
        self.assertEqual(len(kept), len(run.lapse.shots))
        self.assertNotIn("lapse/000999.0.png", kept)                        # 上一趟的不能混進這一趟

    def test_unreadable_folder_only_turns_the_lapse_off(self):
        with patch.object(Path, "glob", side_effect=PermissionError("看不到")), patch.object(Path, "mkdir", side_effect=PermissionError("開不了")):
            lapse = Lapse(self.folder / "lapse")
            lapse.add(0.0, screen().image)
            self.assertEqual(cutoff.pictures(self.folder / "lapse"), {})
        self.assertEqual(lapse.shots, [])

    def test_pictures_from_an_earlier_run_are_left_out(self):
        lapse = Lapse(self.folder)
        for second in (0, 6, 12):
            lapse.add(float(second), screen(second).image)
        for name, when in (("000000.0", 999), ("000006.0", 1000), ("000012.0", 1001)):      # 剛停掉馬上又重開：只差一秒也要分得開
            os.utime(self.folder / f"{name}.png", (when, when))
        self.assertEqual(sorted(cutoff.pictures(self.folder, 1000)), ["lapse/000006.0.png", "lapse/000012.0.png"])
        self.assertEqual(cutoff.pictures(self.folder, 2000), {})             # 手機的時間被調過、對不起來：寧可不放

    def test_a_stuck_moment_keeps_what_happened_before(self):
        run = Run(say=lambda text: None)
        for second in range(0, 30, 2):
            self.time = 1000.0 + second
            run.seen(screen(second))
        view = screen(99, "交付火種")
        for _ in range(3):
            run.moment(view, "走不到任務標記的位置：仇寇啊　前往祭壇")
        run.moment(None, "沒有畫面")
        run.moment(view, "劇情停在這個畫面：仇寇啊　交付火種")
        self.assertEqual([m["about"][:3] for m in run.moments], ["走不到", "走不到", "劇情停"])
        path = run.report(self.folder, "測試")
        names = self.names(path)
        self.assertIn("moments/01/000028.0.png", names)
        self.assertGreaterEqual(sum(name.startswith("moments/01/") for name in names), 6)
        self.assertGreaterEqual(sum(name.startswith("lapse/") for name in names), 4)
        with zipfile.ZipFile(path) as z:
            self.assertEqual(json.loads(z.read("moments/moments.json"))[2]["texts"][0][0], "交付火種")

    def test_the_report_stays_small_and_keeps_the_important_part(self):
        run = Run(say=lambda text: None)
        for second in range(0, 400, 2):
            self.time = 1000.0 + second
            run.seen(screen(second))
        run.moment(screen(7), "走不到：前往祭壇")
        whole = self.names(run.report(self.folder / "a", "測試"))
        with patch.object(running, "LARGEST", 90_000):
            small = run.report(self.folder / "b", "測試")
        self.assertLess(small.stat().st_size, 110_000)
        self.assertLess(len(self.names(small)), len(whole))
        self.assertIn("run.json", self.names(small))
        self.assertIn("moments/moments.json", self.names(small))

    def test_one_run_leaves_one_file(self):
        """全自動一趟可能有好幾項沒做完：後面那一份什麼都有，前面的刪掉；別趟的不動。"""
        other = Run(say=lambda text: None).report(self.folder, "別趟", {})
        other = other.rename(other.with_name("hsr-report-20200101-000000.zip"))
        run = Run(say=lambda text: None)
        run.seen(screen())
        names = iter(("20300101-000001", "20300101-000002"))
        with patch.object(running.time, "strftime", lambda _: next(names)):
            first = run.report(self.folder, "支線沒做完")
            second = run.report(self.folder, "主線沒做完")
        self.assertEqual(sorted(p.name for p in self.folder.glob("*.zip")), [other.name, second.name])
        self.assertNotEqual(first, second)
        with zipfile.ZipFile(second) as z:
            data = json.loads(z.read("run.json"))
        self.assertEqual((data["reason"], [why for _, why in data["reasons"]]), ("主線沒做完", ["支線沒做完", "主線沒做完"]))

    def test_a_short_run_has_nothing_to_send(self):
        run = Run(say=lambda text: None)
        run.seen(screen())
        self.assertFalse(run.seen_any)
        for second in range(0, 30, 2):
            self.time = 1000.0 + second
            run.seen(screen(second))
        self.assertTrue(run.seen_any)

    def test_pictures_survive_when_the_app_is_killed(self):
        lapse = Lapse(self.folder / "lapse")
        for second in range(0, 60, 6):
            lapse.add(float(second), screen(second).image)
        name = cutoff.bundle(self.folder, {"going.json": {"task": "main"}, **cutoff.pictures(self.folder / "lapse", 0, 4)})
        self.assertEqual([n for n in self.names(self.folder / name) if n.startswith("lapse/")], [f"lapse/{t:08.1f}.png" for t in (36, 42, 48, 54)])
        self.assertEqual(cutoff.pictures(self.folder / "nothing"), {})

    def test_desktop_result_survives_a_full_disk(self):
        said, post = [], SimpleNamespace(put=lambda **_: self.fail("沒有檔案可以給"))
        post.say = said.append
        desk_runner.leave(post, SimpleNamespace(report=lambda *_: (_ for _ in ()).throw(OSError("磁碟滿了"))), "已停止")
        self.assertIn("磁碟滿了", said[0])


if __name__ == "__main__":
    unittest.main()
