"""A mailbox outage must not suppress indexing or mask other failures."""

import json
import os
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

SOURCE = Path(__file__).resolve().parents[1] / 'home'
NETWORK_DOWN = 'IMAP error: unexpected BYE response: [NetworkDown] Host unreachable !'
LOGIN_WARNING = '*** IMAP Warning *** Password is being sent in the clear'
BAD_LOGIN = "IMAP command 'LOGIN <user> <pass>' returned an error: [AUTHENTICATIONFAILED]"
WORK = {'name': 'work', 'mbsync_ignore_network_errors': True}
PERSONAL = {'name': 'personal'}


@unittest.skipUnless(shutil.which('chezmoi'), 'requires chezmoi')
class MailSyncTest(unittest.TestCase):
    def sync(self, accounts, diagnostic=NETWORK_DOWN, required_status=0):
        with tempfile.TemporaryDirectory() as directory:
            script = subprocess.check_output([
                'chezmoi', '--config', '/dev/null', '--config-format', 'toml',
                '--source', str(SOURCE), '--persistent-state', str(Path(directory) / 'state.db'),
                '--override-data', json.dumps({'mail': {'accounts': accounts}}),
                'execute-template', '--file', str(SOURCE / 'dot_local/bin/executable_mail-sync.tmpl'),
            ], text=True)
            mocks = """
exec 3>&1
sleep() { echo "sleep $1" >&3; }
mbsync() {
    echo "$*" >&3
    if [[ $1 == -q ]]; then
        echo "$DIAGNOSTIC" >&2
        return 1
    fi
    return "$REQUIRED_STATUS"
}
"""
            return subprocess.run(
                ['bash', '-c', mocks + script], check=False, text=True, capture_output=True, timeout=5,
                env=dict(os.environ, HOME=directory, DIAGNOSTIC=diagnostic, REQUIRED_STATUS=str(required_status)),
            )

    def test_isolate_network_failure_and_keep_journal_diagnostic(self):
        result = self.sync([PERSONAL, WORK, {'name': 'other'}])
        self.assertEqual(result.returncode, 0)
        self.assertEqual(result.stdout.splitlines(), ['personal other', '-q work'])
        self.assertIn(NETWORK_DOWN, result.stderr)

    def test_davmail_timeout_after_login_warning(self):
        timeout = 'Socket error on 127.0.0.1 (127.0.0.1:1143): timeout.'
        result = self.sync([WORK], LOGIN_WARNING + '\n' + timeout)
        self.assertEqual(result.returncode, 0)
        self.assertEqual(result.stdout.splitlines(), ['-q work'])
        self.assertIn(LOGIN_WARNING, result.stderr)
        self.assertIn(timeout, result.stderr)

    def test_keep_required_failure_and_retries(self):
        result = self.sync([WORK, PERSONAL], required_status=1)
        self.assertEqual(result.returncode, 1)
        self.assertEqual(result.stdout.splitlines(), [
            'personal', '-q work', 'sleep 30', 'personal', '-q work', 'sleep 90', 'personal', '-q work',
        ])

    def test_fail_closed_on_authentication_mixed_and_empty_errors(self):
        for error in (BAD_LOGIN, NETWORK_DOWN + '\n' + BAD_LOGIN, LOGIN_WARNING, ''):
            with self.subTest(error=error):
                result = self.sync([WORK], error)
                self.assertEqual(result.returncode, 1)
                self.assertEqual(result.stdout.splitlines(), ['-q work', 'sleep 30', '-q work', 'sleep 90', '-q work'])

    def test_no_opt_in_keeps_all_channels(self):
        result = self.sync([PERSONAL, {'name': 'other', 'mbsync_ignore_network_errors': False}])
        self.assertEqual(result.returncode, 0)
        self.assertEqual(result.stdout.splitlines(), ['-a'])
