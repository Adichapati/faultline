"""The guard is process-wide and permanent, so each check runs in its own Python process."""
import subprocess
import sys
import textwrap
import unittest

from tests.helpers import FolderCase

PRELUDE = """
import sys, os, sqlite3, subprocess, socket
from pathlib import Path
from faultline import guard
root, out = Path(sys.argv[1]), Path(sys.argv[2])
guard.install(out, hosts={("127.0.0.1", 9)})
"""


class GuardTest(FolderCase):
    def attempt(self, code):
        self.put("app.toml", "a = 1\n")
        out = self.root.parent / "out"
        out.mkdir(exist_ok=True)
        done = subprocess.run([sys.executable, "-c", PRELUDE + textwrap.dedent(code), str(self.root), str(out)],
                              capture_output=True, text=True, timeout=30)
        return done.returncode, done.stderr

    def test_changes_to_the_investigated_system_are_blocked(self):
        attempts = {
            "write": "open(root / 'app.toml', 'w')",
            "append": "open(root / 'app.toml', 'a')",
            "create": "(root / 'new.txt').write_text('x')",
            "delete": "os.remove(root / 'app.toml')",
            "rename": "os.rename(root / 'app.toml', root / 'b.toml')",
            "mkdir": "os.mkdir(root / 'd')",
            "low-level open": "os.open(root / 'app.toml', os.O_RDWR)",
            "chmod": "os.chmod(root / 'app.toml', 0o600)",
            "writable database": "sqlite3.connect(root / 'x.db')",
            "git commit": "subprocess.run(['git', 'commit', '-m', 'x'])",
            "git with injected config": "subprocess.run(['git', '-c', 'core.pager=evil', 'log'])",
            "other program": "subprocess.run(['cmd', '/c', 'dir'])",
            "shell": "os.system('echo hi')",
            "unlisted host": "socket.create_connection(('203.0.113.5', 443), timeout=1)",
        }
        for name, code in attempts.items():
            with self.subTest(name):
                status, err = self.attempt(code)
                self.assertNotEqual(status, 0)
                self.assertIn("ReadOnlyViolation", err)

    def test_reading_and_writing_to_the_output_folder_still_work(self):
        status, err = self.attempt("""
            assert open(root / 'app.toml').read()
            (out / 'report.md').write_text('ok')
            from faultline.gitread import GIT
            subprocess.run([*GIT, 'log', '-1'], cwd=root, capture_output=True)
        """)
        self.assertEqual(status, 0, err)


if __name__ == "__main__":
    unittest.main()
