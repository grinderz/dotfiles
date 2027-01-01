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
    def setUp(self):
        self.home = Path(self.enterContext(tempfile.TemporaryDirectory()))

    def archive(self, platform, profile=PROFILE, *, xdg=None, **overrides):
        # The Codex modify script also runs chezmoi, using the default config.
        config = (xdg or self.home / '.config') / 'chezmoi/chezmoi.toml'
        config.parent.mkdir(parents=True, exist_ok=True)
        config.write_text(profile)
        data = {'chezmoi': {'os': platform}, **overrides}
        env = {'HOME': self.home, 'TMPDIR': self.home, 'PATH': os.environ['PATH']}
        if xdg is not None:
            env['XDG_CONFIG_HOME'] = xdg
        return subprocess.run([
            'chezmoi', '--source', ROOT / 'home', '--destination', self.home,
            '--config', config, '--refresh-externals=never',
            '--override-data', json.dumps(data), 'archive', '--format', 'tar',
        ], check=False, env=env, capture_output=True)

    def render(self, *args, **kwargs):
        result = self.archive(*args, **kwargs)
        self.assertEqual(result.returncode, 0, result.stderr.decode())
        with tarfile.open(fileobj=io.BytesIO(result.stdout)) as archive:
            return {f.name: archive.extractfile(f).read() if f.isfile() else f.linkname for f in archive}

    def test_openwrt_links_follow_each_synced_directory(self):
        synced = self.home / 'sync/openwrt'
        (synced / 'buildroot').mkdir(parents=True)
        files = self.render('linux')
        links = {k: v for k, v in files.items() if k.startswith('.config/openwrt-')}
        self.assertEqual(links, {'.config/openwrt-buildroot': str(synced / 'buildroot')})

        (self.home / '.config/openwrt-buildroot').symlink_to('../sync/openwrt/buildroot')
        (self.home / '.config/openwrt-infra/scripts').mkdir(parents=True)
        for project in ('feed-builder', 'openconnect', 'infra'):
            (synced / project).mkdir()
        files = self.render('darwin')
        links = {k: v for k, v in files.items() if k.startswith('.config/openwrt-')}
        self.assertEqual(links, {
            '.config/openwrt-buildroot': str(synced / 'buildroot'),
            '.config/openwrt-feed-builder': str(synced / 'feed-builder'),
            '.config/openwrt-openconnect': str(synced / 'openconnect'),
            '.config/openwrt-infra': '',
            '.config/openwrt-infra/source': str(synced / 'infra'),
        })
        files = self.render('linux', xdg=self.home / 'custom')
        self.assertFalse(any(f.startswith('.config/openwrt-') for f in files))

    def test_homelab_links_only_the_synced_inventory(self):
        synced = self.home / 'sync/homelab'
        synced.mkdir(parents=True)
        local = self.home / '.config/homelab'
        for path in ('hosts/example/config.mk', 'cloud-sync/.env'):
            (local / path).parent.mkdir(parents=True)
            (local / path).touch()
        files = self.render('linux')
        self.assertFalse(any(f.startswith('.config/homelab') for f in files))

        (synced / 'chezmoi.toml').write_text('[data]\n')
        files = self.render('darwin')
        links = {k: v for k, v in files.items() if k.startswith('.config/homelab')}
        self.assertEqual(links, {
            '.config/homelab': '',
            '.config/homelab/source': str(synced),
        })
        files = self.render('linux', xdg=self.home / 'custom')
        self.assertFalse(any(f.startswith('.config/homelab') for f in files))

    def test_openwrt_conflicts_preserve_local_data(self):
        synced = self.home / 'sync/openwrt/infra'
        synced.mkdir(parents=True)
        self.check_source_conflicts('.config/openwrt-infra', synced)

    def test_homelab_conflicts_preserve_local_data(self):
        synced = self.home / 'sync/homelab'
        synced.mkdir(parents=True)
        (synced / 'chezmoi.toml').write_text('[data]\n')
        self.check_source_conflicts('.config/homelab', synced)

    def check_source_conflicts(self, directory, synced):
        parent = self.home / directory
        parent.parent.mkdir()
        parent.symlink_to(synced)
        files = self.render('linux')
        self.assertFalse(any(f.startswith(directory) for f in files))
        parent.unlink()
        parent.mkdir()
        link = parent / 'source'
        for target in (None, self.home, self.home / 'missing'):
            with self.subTest(target=target):
                if target is None:
                    link.mkdir()
                else:
                    link.symlink_to(target)
                try:
                    result = self.archive('linux')
                    self.assertNotEqual(result.returncode, 0)
                    self.assertIn(str(link), result.stderr.decode())
                finally:
                    if target is None:
                        link.rmdir()
                    else:
                        link.unlink()

    def test_documented_workstation_without_server_profiles(self):
        for system in ('linux', 'darwin'):
            with self.subTest(system=system):
                files = self.render(system)
                self.assertIn('.config/git/config.work.inc', files)
                self.assertIn(b'host router-example', files['.ssh/config'])
                self.assertFalse(any(f.startswith(('.config/homelab', '.config/openwrt-')) for f in files))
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
