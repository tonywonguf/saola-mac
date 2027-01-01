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
        self.stub("lsof", "echo 123")
        (self.work / "json.py").write_text("raise SystemExit('wrong json module')\n")
        r = self.saola("test")
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn("out: Clean text.", r.stdout)

    def test_no_request_to_this_mac_goes_to_a_proxy(self):
        answer = json.dumps({"choices": [{"message": {"content": "Clean text."}}]})
        self.stub("curl", f"""case " $* " in *" --noproxy "*) echo '{answer}' ;; *) exit 22 ;; esac""")
        self.stub("lsof", "echo 123")
        r = self.saola("test")
        self.assertIn("out: Clean text.", r.stdout, r.stderr)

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

    def test_status_says_when_another_account_has_the_port(self):
        self.stub("curl", "exit 0")
        self.stub("ollama", "echo s1-mini:latest")
        # Without -a, lsof also lists the files of this account that have no port.
        self.stub("lsof", 'case " $* " in *" -a -u $(id -u) -iTCP:114"*) echo 123 ;; *) exit 1 ;; esac')
        out = self.saola("status").stdout
        self.assertIn("handy-guard running on 127.0.0.1:11436\n", out)
        self.assertIn("ollama      running on 127.0.0.1:11434\n", out)
        self.stub("lsof", "exit 1")
        out = self.saola("status").stdout
        self.assertIn("handy-guard NOT yours", out)
        self.assertIn("another account runs it", out)
        self.assertEqual(self.saola("test").returncode, 1)

    def test_status_names_another_account_that_hides(self):
        self.stub("ollama", 'echo "$*" >>"$HOME/ollama.log"')
        self.stub("brew", "exit 1")
        self.stub("curl", "exit 22")
        self.stub("lsof", "exit 1")
        out = self.saola("status").stdout
        self.assertIn("handy-guard NOT yours", out)
        self.assertIn("another account runs it", out)
        self.assertIn("another account", self.saola("test").stderr)
        self.saola("uninstall")
        self.assertNotIn("rm s1-mini", (self.dir / "home/ollama.log").read_text())
        self.stub("curl", "exit 7")
        out = self.saola("status").stdout
        self.assertIn("handy-guard NOT running", out)
        self.assertIn("ollama      NOT running", out)

    def test_setup_stops_when_another_account_has_the_port(self):
        self.stub("curl", "exit 0")
        self.stub("ollama", "echo s1-mini:latest")
        self.stub("brew", "exit 0")
        self.stub("lsof", "exit 1")
        (self.dir / "home/Applications/Handy.app").mkdir(parents=True)
        r = self.saola("setup")
        self.assertEqual(r.returncode, 1)
        self.assertIn("another account on this Mac uses 127.0.0.1:11436", r.stderr)
        self.assertIn("saola uninstall", r.stderr)
        self.assertNotIn("9. Handy cleanup settings", r.stdout)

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
