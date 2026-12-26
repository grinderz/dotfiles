from pyinfra.context import host

from util import sudoers_template, template_paths

# Lenovo conservation mode toggle from the user session (waybar on-click):
# allow passwordless tee to the ideapad sysfs node
sudoers_template(
    name='render /etc/sudoers.d/battery-conservation',
    **template_paths('/etc/sudoers.d/battery-conservation'),
    users=host.data.conservation_users,
    node=host.data.conservation_node,
)
