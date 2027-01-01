"""Tests for bin/saola with stubs on PATH. Run: python3 -m unittest discover tests"""

import json
import os
import pathlib
import subprocess
import tempfile
import unittest

ROOT = pathlib.Path(__file__).resolve().parent.parent


class SaolaTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.dir = pathlib.Path(tmp.name).resolve()
        self.work = self.dir / "work"  # the current folder of the run
        self.work.mkdir()
        (self.dir / "stubs").mkdir()
        (self.dir / "home").mkdir()

    def stub(self, name, script):
        p = self.dir / "stubs" / name
        p.write_text("#!/bin/bash\n" + script + "\n")
        p.chmod(0o755)

    def saola(self, *args, **more):
        env = dict(
            os.environ,
            HOME=str(self.dir / "home"),
            PATH=f"{self.dir / 'stubs'}:{os.environ['PATH']}",
            SAOLA_ALLOW_NON_MAC="1",
            **more,
        )
        for name in ("SAOLA_DATA", "SAOLA_HANDY_SETTINGS"):
            env.pop(name, None)
        return subprocess.run(
            [str(ROOT / "bin/saola"), *args],
            cwd=self.work, env=env, capture_output=True, text=True,
        )

    def test_test_command_does_not_import_from_the_current_folder(self):
        answer = json.dumps({"choices": [{"message": {"content": " Clean text. "}}]})
        self.stub("curl", f"echo '{answer}'")
        (self.work / "json.py").write_text("raise SystemExit('wrong json module')\n")
        r = self.saola("test")
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn("out: Clean text.", r.stdout)

    def test_settings_helper_does_not_import_from_the_current_folder(self):
        for name in ("brew", "ollama"):
            self.stub(name, "exit 0")
        self.stub("curl", "exit 1")
        d = self.dir / "home/Library/Application Support/com.pais.handy"
        d.mkdir(parents=True)
        (d / "settings_store.json").write_text('{"settings": {}}')
        (self.work / "json.py").write_text("raise SystemExit('wrong json module')\n")
        r = self.saola("setup", "--dry-run", PYTHONPATH=":/usr/lib/none")
        self.assertIn("would change the Handy cleanup settings", r.stdout, r.stderr)

    def test_uninstall_ignores_the_handy_of_another_account(self):
        for name in ("brew", "ollama", "osascript", "sleep"):
            self.stub(name, "exit 0")
        # Without -u, pgrep also finds the processes of other accounts.
        self.stub("pgrep", 'case " $* " in *" -u "*) exit 1 ;; *) exit 0 ;; esac')
        d = self.dir / "home/Library/Application Support/com.pais.handy"
        d.mkdir(parents=True)
        (d / "settings_store.json").write_text("new")
        (d / "settings_store.json.bak-saola").write_text("old")
        r = self.saola("uninstall")
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertEqual((d / "settings_store.json").read_text(), "old")


if __name__ == "__main__":
    unittest.main()
