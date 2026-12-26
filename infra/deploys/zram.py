from pyinfra.context import host
from pyinfra.operations import files, systemd

from util import template_paths

device = host.data.zram_device

conf = files.template(
    name='render /etc/systemd/zram-generator.conf',
    **template_paths('/etc/systemd/zram-generator.conf'),
    device=device,
    mode='644',
    _sudo=True,
)

if conf.changed:
    systemd.service(
        name=f'enable and restart systemd-zram-setup@{device}',
        service=f'systemd-zram-setup@{device}.service',
        enabled=True,
        restarted=True,
        daemon_reload=True,
        _sudo=True,
    )
