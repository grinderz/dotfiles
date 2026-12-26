"""Render the README profile with no private files, services or apply."""

import io
import json
import os
import shutil
import subprocess
import tarfile
import tempfile
import tomllib
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
PRIVATE = (ROOT / 'README.md').read_text().split('## Private data\n', 1)[1]
PROFILE = PRIVATE.split('```toml\n', 1)[1].split('```', 1)[0]


@unittest.skipUnless(shutil.which('chezmoi') and shutil.which('jq'), 'requires chezmoi and jq')
class BootstrapTest(unittest.TestCase):
    def render(self, platform, profile=PROFILE, **overrides):
        with tempfile.TemporaryDirectory() as directory:
            # The Codex modify script also runs chezmoi, using the default config.
            config = Path(directory) / '.config/chezmoi/chezmoi.toml'
            config.parent.mkdir(parents=True)
            config.write_text(profile)
            data = {'chezmoi': {'os': platform}, **overrides}
            output = subprocess.check_output([
                'chezmoi', '--source', ROOT / 'home', '--destination', directory,
                '--config', config, '--refresh-externals=never',
                '--override-data', json.dumps(data), 'archive', '--format', 'tar',
            ], env={'HOME': directory, 'TMPDIR': directory, 'PATH': os.environ['PATH']})
            with tarfile.open(fileobj=io.BytesIO(output)) as archive:
                return {f.name: archive.extractfile(f).read() if f.isfile() else None for f in archive}

    def test_documented_workstation_without_server_profiles(self):
        for system in ('linux', 'darwin'):
            with self.subTest(system=system):
                files = self.render(system)
                self.assertIn('.config/git/config.work.inc', files)
                self.assertIn(b'host router-example', files['.ssh/config'])
                self.assertFalse(any(f.startswith(('.config/homelab/', '.config/openwrt-')) for f in files))
                self.assertNotIn('.local/bin/claude-prune-sessions', files)
                self.assertNotIn('.config/systemd/user/goimapnotify.service', files)
                self.assertNotIn('.local/bin/notify', files)

    def test_personal_profile_without_shared_ssh_keys(self):
        profile = PROFILE.split('[data.work]')[0] + '[data.personal]' + PROFILE.split('[data.personal]')[1]
        files = self.render('linux', profile, personal={'hosts': [{'name': 'router-example', 'key': False}]})
        self.assertNotIn('.config/git/config.work.inc', files)
        self.assertIn(b'host router-example', files['.ssh/config'])
        self.assertNotIn(b'host', [line.strip().lower() for line in files['.ssh/config'].splitlines()])

    def test_aerospace_shortcuts_have_no_conflicts(self):
        for mod, alt, cmd in [('ctrl', 'alt', 'cmd'), ('alt', 'ctrl', 'cmd'), ('cmd', 'alt', 'ctrl')]:
            with self.subTest(mod=mod):
                files = self.render('darwin', desktop={'aerospace_mod': mod})
                config = tomllib.loads(files['.config/aerospace/aerospace.toml'].decode())
                bindings = config['mode']['main']['binding']
                self.assertIn('screenshot-mac window', bindings[f'{mod}-{alt}-p'])
                self.assertIn('qr-mac', bindings[f'{mod}-{alt}-o'])
                self.assertIn('screenshot-mac output', bindings[f'{mod}-{cmd}-p'])
                self.assertIn('screen-record-mac output', bindings[f'{mod}-{cmd}-o'])
                self.assertIn('clipboard-history', bindings[f'{mod}-{cmd}-c'])
                for mode in config['mode'].values():
                    seen = set()
                    for chord in mode['binding']:
                        *modifiers, key = chord.split('-')
                        self.assertEqual(len(modifiers), len(set(modifiers)), chord)
                        normalized = (frozenset(modifiers), key)
                        self.assertNotIn(normalized, seen, chord)
                        seen.add(normalized)
