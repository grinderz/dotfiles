"""Resolve deploy sources offline, including conditional and per-profile files."""

import runpy
import sys
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import ANY, MagicMock, patch

INFRA = Path(__file__).resolve().parents[1] / 'infra'
DEPLOYS = (
    'backup-boot',
    'battery',
    'btrbk',
    'docker',
    'limine',
    'modprobe',
    'nftables',
    'openconnect',
    'pam',
    'snapper',
    'sshd',
    'storage-health',
    'systemd',
    'zram',
)


class HostData(dict):
    __getattr__ = dict.__getitem__


def deploy(system, deploys):
    # Load the real deploys and defaults, with no pyinfra, SSH or private TOML.
    modules = {
        f'pyinfra{suffix}': MagicMock()
        for suffix in (
            '',
            '.context',
            '.facts.files',
            '.facts.server',
            '.operations',
            '.operations.files',
        )
    }
    host = modules['pyinfra.context'].host
    facts = modules['pyinfra.facts.server']
    values = {
        facts.Os: 'Darwin' if system == 'macos' else 'Linux',
        facts.Home: '/home/test',
        facts.Users: {},
    }
    host.get_fact.side_effect = lambda fact, **kwargs: values.get(fact)
    with patch.dict(sys.modules, modules):
        util = SimpleNamespace(**runpy.run_path(str(INFRA / 'util.py')))
        util.chezmoi_data = lambda key: {}
        util.chezmoi_work_data = lambda: {
            'openconnect_profiles': [{'name': 'work', 'enabled': True}],
            'openconnect_csd_wrapper': {'device_uniqueid': 'test'},
        }
        sys.modules['util'] = util
        host.data = HostData(runpy.run_path(str(INFRA / 'group_data' / f'{system}.py')))
        host.data.update(
            btrbk={'ssh': {'resume_calendar': 'daily'}},
            limine={'conf_timeout': 5},
            bootmirror_mountpoint='/boot-mirror',
            systemd_networks=[{'file': 'test.network'}],
            snapper_backup_configs=[{'name': 'test'}],
            snapper_backup_mounts=[
                {
                    'name': 'test',
                    'uuid': 'test',
                    'path': '/media/test',
                    'fstype': 'btrfs',
                    'opts': 'noauto',
                }
            ],
        )
        for deploy in deploys:
            runpy.run_path(str(INFRA / 'deploys' / f'{deploy}.py'))

    return modules['pyinfra.operations']


class InfraTemplatesTest(unittest.TestCase):
    def transfers(self, operations):
        files = operations.files
        for op, suffix in ((files.put, ''), (files.template, '.j2')):
            for call in op.call_args_list:
                args = call.kwargs
                src, dest = args['src'], args['dest']
                if src.startswith('templates/etc/sudoers.d/'):
                    # Check the staged render and use the final path for the mirror.
                    name = Path(src).stem
                    staging = f'/var/tmp/.pyinfra-staging-{name}'
                    self.assertEqual(dest, staging)
                    self.assertEqual(args['mode'], '440')
                    self.assertTrue(args['_sudo'])
                    dest = f'/etc/sudoers.d/{name}'
                    operations.server.shell.assert_any_call(
                        name=ANY,
                        commands=[
                            f'visudo -c -q -f {staging} && cp -p {staging} {dest}'
                        ],
                        _sudo=True,
                    )
                yield src, dest, suffix

    def test_deploy_sources(self):
        linux = list(self.transfers(deploy('linux', DEPLOYS)))
        macos = list(self.transfers(deploy('macos', ['openconnect'])))
        sources = set()
        for src, dest, suffix in linux + macos:
            with self.subTest(dest=dest):
                self.assertTrue((INFRA / src).is_file(), src)
                sources.add(src)
                if src.startswith(('templates/etc/', 'templates/usr/')):
                    self.assertEqual(src, f'templates{dest}{suffix}')
                else:
                    self.assertEqual(suffix, '.j2')
                    self.assertTrue(src.endswith(suffix))
        expected = {
            path.relative_to(INFRA).as_posix()
            for tree in (
                'etc',
                'usr',
                'network',
                'openconnect',
                'pacman-hooks',
                'snapper',
            )
            for path in (INFRA / 'templates' / tree).rglob('*')
            if path.is_file()
        }
        self.assertSetEqual(sources, expected)
        dns = {
            '/etc/vpnc/post-connect.d/dns-vpn',
            '/etc/vpnc/post-disconnect.d/dns-default',
        }
        self.assertTrue(dns.isdisjoint(dest for _, dest, _ in linux))
        self.assertTrue(dns.issubset(dest for _, dest, _ in macos))
