"""Build small incident folders on disk for tests."""
import json
import os
import subprocess
import tempfile
import unittest
from pathlib import Path


class FolderCase(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.addCleanup(self._tmp.cleanup)
        self.root = Path(self._tmp.name).resolve() / "incident"
        self.root.mkdir()

    def put(self, path, content):
        target = self.root / path
        target.parent.mkdir(parents=True, exist_ok=True)
        text = content if isinstance(content, str) else json.dumps(content, indent=2)
        target.write_text(text, "utf-8", newline="\n")
        return target

    def git(self, *args, when="2026-11-01T10:00:00+00:00", repo="repo"):
        env = {**os.environ, "GIT_AUTHOR_DATE": when, "GIT_COMMITTER_DATE": when, "GIT_AUTHOR_NAME": "Meera Nair",
               "GIT_AUTHOR_EMAIL": "meera@corp.example", "GIT_COMMITTER_NAME": "Meera Nair",
               "GIT_COMMITTER_EMAIL": "meera@corp.example"}
        return subprocess.run(["git", "-c", "core.autocrlf=false", "-c", "commit.gpgsign=false", *args],
                              cwd=self.root / repo, env=env, check=True, capture_output=True, text=True).stdout.strip()
