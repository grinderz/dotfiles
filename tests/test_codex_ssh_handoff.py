"""Exercise the sender and the bundled recipient in a disposable local mailbox."""

import os
import stat
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

HELPER = (Path(__file__).resolve().parents[1] / 'home/dot_codex/skills'
          / 'codex-ssh-handoff/scripts/exchange.py')


class ExchangeTests(unittest.TestCase):
    def run_helper(self, *args, status=0, bundled=False):
        helper = self.folder / 'exchange.py' if bundled else HELPER
        result = subprocess.run([sys.executable, '-IB', helper, *args], check=False, cwd=self.parent,
                                capture_output=True, text=True, timeout=10)
        self.assertEqual(result.returncode, status, result.stderr)
        return result.stdout.strip()

    def setUp(self):
        self.parent = Path(self.enterContext(tempfile.TemporaryDirectory())).resolve()
        self.body = self.parent / 'note.txt'
        self.body.write_text('Project notes with UTF-8 punctuation — draft')
        task = self.run_helper('create', self.parent, 'example', '--file', self.body,
                               '--attach', self.body)
        self.folder = Path(task).parent
        self.assertEqual(stat.S_IMODE(self.folder.stat().st_mode), 0o700)
        self.assertEqual((self.folder / self.body.name).read_bytes(), self.body.read_bytes())
        self.assertEqual((self.folder / 'exchange.py').read_bytes(), HELPER.read_bytes())

    def test_round_trip_no_overwrite_and_stop(self):
        self.run_helper('wait', self.folder, 'reply', '1', '--timeout', '0', status=2)
        self.run_helper('send', self.folder, 'task', '2', '--file', self.body, status=1)
        send = ('send', self.folder, 'reply', '1', '--file', self.body)
        original = self.body.read_text()
        reply = Path(self.run_helper(*send, bundled=True))
        self.assertEqual(stat.S_IMODE(reply.stat().st_mode), 0o600)
        self.body.write_text('Changed')
        self.run_helper(*send, status=1)
        text = self.run_helper('wait', self.folder, 'reply', '1', '--timeout', '0')
        self.assertEqual(text, f'{original}\n\n{self.folder.name} REPLY 1')
        self.run_helper('send', self.folder, 'task', '2', '--file', self.body)
        self.run_helper('stop', self.folder, '--file', self.body)
        self.run_helper('wait', self.folder, 'task', '2', '--timeout', '0', status=3, bundled=True)
        self.run_helper('send', self.folder, 'reply', '2', '--file', self.body, status=1)

    def test_reject_unsafe_and_mismatched_replies(self):
        path = self.folder / 'reply-1.md'
        wait = ('wait', self.folder, 'reply', '1', '--timeout', '0')
        path.symlink_to(self.body)
        self.run_helper(*wait, status=1)
        path.unlink()
        path.write_text(f'Wrong round\n{self.folder.name} REPLY 2\n')
        os.chmod(path, 0o600)
        self.run_helper(*wait, status=1)
        path.write_text(f'World-readable\n{self.folder.name} REPLY 1\n')
        os.chmod(path, 0o644)
        self.run_helper(*wait, status=1)
