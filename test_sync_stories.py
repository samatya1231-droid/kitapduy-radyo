"""Offline checks for both GitHub Actions dispatch forms."""
import json
from pathlib import Path
import tempfile
import unittest

from sync_stories import BEGIN, EMPTY, END, ROOT, WORKFLOWS, sync


class StoryMenuTest(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.folder = self.root / "stories"
        self.folder.mkdir()
        self.forms = []
        for name in WORKFLOWS:
            relative = Path(".github/workflows") / name
            form = self.root / relative
            form.parent.mkdir(parents=True, exist_ok=True)
            form.write_bytes((ROOT / relative).read_bytes())
            self.forms.append(form)

    def assertMenus(self, names):
        for form in self.forms:
            content = form.read_text(encoding="utf-8")
            block = content.split("      oyku:\n")[1].split("      dakika:\n")[0]
            self.assertIn("        type: choice\n", block)
            menu = block.split(BEGIN)[1].split(END)[0].splitlines()
            self.assertEqual(json.loads(menu[0].split(": ", 1)[1]), names[0])
            self.assertEqual(menu[1].strip(), "options:")
            self.assertEqual([json.loads(line.split("- ", 1)[1]) for line in menu[2:]], names)

    def test_add_rename_remove_and_empty(self):
        story = self.folder / "son-vapur.txt"
        story.touch()
        other = self.folder / "Çocuk" / "Ayşe'nin Günü #1.TXT"
        other.parent.mkdir()
        other.touch()
        (self.folder / "oyun.yapim.json").touch()
        (self.folder / "dizin.txt").mkdir()
        (self.folder / "A.txt").touch()
        original = [p.read_bytes() for p in self.forms]
        self.assertTrue(sync(self.root, check=True))
        self.assertEqual(original, [p.read_bytes() for p in self.forms])
        self.assertTrue(sync(self.root))
        self.assertMenus(["son-vapur.txt", "A.txt", "Çocuk/Ayşe'nin Günü #1.TXT"])
        self.assertFalse(sync(self.root))
        other.rename(self.folder / "B.txt")
        story.unlink()
        sync(self.root)
        self.assertMenus(["A.txt", "B.txt"])
        (self.folder / "A.txt").unlink()
        (self.folder / "B.txt").unlink()
        sync(self.root)
        self.assertMenus([EMPTY])

    def test_expression_filename_and_broken_markers_cannot_overwrite_workflows(self):
        forbidden = self.folder / ("$" + "{{ github.token }}.txt")
        forbidden.touch()
        with self.assertRaises(ValueError):
            sync(self.root)
        forbidden.unlink()
        before = self.forms[0].read_bytes()
        self.forms[1].write_text("no markers", encoding="utf-8")
        with self.assertRaises(ValueError):
            sync(self.root)
        self.assertEqual(self.forms[0].read_bytes(), before)
