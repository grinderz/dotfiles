# dotfiles

Configuration for Arch Linux and macOS workstations.

* **chezmoi** renders user configuration from `home/`. Templates select
  platform and host settings with `.chezmoi.os` and `.chezmoi.hostname`.
* **pyinfra** configures system files and services from `infra/` locally
  or over SSH. Install the packages for each deploy first. The `pacman`
  deploy configures the package manager.

For a new system, start with the [installation guide](install/README.md)
and [workstation bootstrap](#bootstrap-of-a-new-machine).

## Usage

Run `make` or `make help` to list the available targets. Use `make lint.shellcheck`
to run ShellCheck on its own.

```sh
# dotfiles
make dotfiles.status                                # what differs, one line per file
make dotfiles.diff                                  # preview changes without applying them
make dotfiles.apply args="--dry-run --verbose"      # show the planned changes without applying them
make dotfiles.apply                                 # reloads sway/waybar/mako (AeroSpace/sketchybar) only when their configs changed
make dotfiles.verify                                # exit nonzero for file changes or pending scripts
make dotfiles.add/.config/foo/bar.conf              # adopt a file, path relative to $HOME
make dotfiles.merge/.config/foo/bar.conf            # three-way merge an edited file back
make dotfiles.merge-all                             # same, for everything that differs

# system, single host/group + single deploy; --diff is always on
make infra.local.linux.local deploy=pacman args="--dry"   # on the machine itself, no ssh
make infra.linux.example-host deploy=systemd args="--dry" # replace example-host with an inventory limit
```

`make dotfiles.%` forwards the verb and lowercase `args` to chezmoi.
For example, `make dotfiles.status args="$HOME/.config/fish"` limits the
output to Fish settings. Use `status` to list affected paths.
Keep full diffs and verbose previews private. They can include rendered secrets.

For pyinfra, the last target component selects a host or inventory group via
`--limit`. Pyinfra prompts for remote sudo interactively.

To run deploys on a managed host locally (no ssh), its own
`~/.config/chezmoi/chezmoi.toml` declares the same host as `@local` —
group and data stay identical, only `name` differs:

```toml
[[data.infra.linux]]
name = '@local'        # instead of the ssh host name
group = 'somehost'
[data.infra.linux.data]
# same data as in the ssh variant
```

```sh
make infra.local.linux.somehost deploy=pacman args="--dry"
```

## SSH / YubiKey

Auth key is ed25519-sk (FIDO2). paramiko cannot read sk key files and
gpg-agent refuses to host them, so each `infra.linux.*` run wraps pyinfra in a
throwaway OpenSSH agent with the key loaded (`PYINFRA_SSH_KEY` in the
Makefile: the machine's personal key, `personal_key` / `personal_key_by_host`
below, through `.chezmoitemplates/personal-key`). Requires pyinfra >= 3.10
(agent-held sk keys, PR 1858).

SSH reuses authenticated connections with `ControlMaster auto` and
`ControlPersist 10m`. In one test with several FIDO tokens plugged in, a
fresh connection took 3.5–6 seconds and a reused connection took 37 ms.
After switching networks, check the existing socket with `ssh -O check HOST`
and drop a stale one with `ssh -O exit HOST`.

Git uses SSH signatures (`gpg.format = ssh`). Set the default key and
optional per-host overrides in the shared private TOML.

```toml
[data.personal]
personal_key = "~/.ssh/id_ed25519_sk_rk_personal"
personal_key_by_host = { "<hostname>" = "~/.ssh/id_ed25519_sk_rk_personal-<machine>" }
```

The lookup uses `.chezmoi.hostname`. Check it from the checkout with
`chezmoi --source "$PWD/home" execute-template '{{ .chezmoi.hostname }}'`.
On macOS, DHCP can change the hostname when `HostName` is unset.
If needed, set a stable name with `sudo scutil --set HostName example-mac`,
substituting the hostname used in the map. `ComputerName` and
`LocalHostName` are independent.

The selected key supplies `user.signingKey` in `config.personal.inc.tmpl`
and `IdentityFile` for the corresponding SSH hosts. To use an existing
resident credential, run `ssh-keygen -K` in an empty private directory
and verify the public key fingerprint before installing the files.
For a new credential, choose a unique machine label and an unused path.

```sh
machine=example-mac
ssh-keygen -t ed25519-sk -O resident -O "application=ssh:personal-$machine" \
    -f "$HOME/.ssh/id_ed25519_sk_rk_personal-$machine"
```

Register the public key with each forge for both authentication and
signing. Add the key to `ssh/allowed_signers` in the shared folder and
use the same principal for every key of the identity. Review the
fingerprint before sharing this change. A retired key can keep its line
with `valid-before="YYYYMMDD"` so Git can still verify older commits.

After applying, check `git config --get user.signingKey` and run
`git verify-commit HEAD` in a checkout with a known signed tip.
`~/.ssh/allowed_signers` links into the shared folder. If its target is
missing, local signature verification fails even when signing works.

If `gpg --card-status` shows `[none]` for every key with two CCID
tokens connected, check which card scdaemon selected. To identify the
intended card, connect that token alone, run `gpg --card-status`, and
check its key fingerprints. Note the full OpenPGP application ID locally.
Reconnect both tokens and use that ID to select the card.

```sh
# Substitute the intended card's full OpenPGP application ID.
gpg-connect-agent 'scd serialno --demand=APPLICATION_ID' \
                  'scd learn --force' /bye
```

If a prompt cannot be shown at all (`ssh sign request failed: No such file
or directory <Pinentry>` in `journalctl --user`), the agent came up without
a display: `systemctl --user restart gpg-agent.service`, then a fresh
terminal (fish runs `updatestartuptty`) keeps it that way.

## Shared state (syncthing folder `dotfiles`)

Share the `dotfiles` folder (`~/sync/dotfiles`) only with trusted devices.
It contains private template data and trust settings. Keep secrets in the
password store. Chezmoi manages the links to the following paths.

| path | what |
|---|---|
| `chezmoi/chezmoi.toml` | the private template data below, so it no longer has to be copied between machines by hand |
| `ssh/allowed_signers` | git signing keys of every machine (see SSH / YubiKey) |
| `yubico/u2f_keys`, `u2f_keys_bio` | pam_u2f registrations for sudo and swaylock |
| `wallpapers/` | the set `sync-brave-wallpapers` fills (`-n` lists what it would copy) and sway, `lock` and the macOS autostart pick from |
| `claude/` | Claude Code auto memory of every synced checkout, work and personal (see the claude wrapper) and `claude/CLAUDE.md`, the global instructions linked as `~/.claude/CLAUDE.md`; the session transcripts live apart, in the `ai` folder below |

**Upgrading an existing workstation.** Server and router profiles now
have their own sources. A clean `make dotfiles.verify` says nothing about
files that dotfiles no longer manages. Keep a private copy of the old
settings until you have compared the new files, permissions and symlink
targets on each workstation.

* In the `homelab` README, follow *Migrating an existing workstation*.
  Keep `url` under `[data.notify]` here for the desktop client. To keep
  the Claude SSH prompt, set `ssh_host` under `[data.agents]` to the SSH
  alias previously used as `homelab.deploy_host`. After rotating a server
  password, use the homelab profile commands for the affected host.
  `pass-rotate` no longer inspects server settings. Retire only obsolete
  unscoped copies under `~/.config/homelab/`. Keep the new `hosts/` tree.
* In the `openwrt-infra` README, follow *Switching existing clients*.
  Check scheduled jobs and backup destinations before
  retiring old profiles in `~/.config/openwrt-scripts/`. Check the build
  and VPN tools separately as described below.

**Homelab.** Share `~/sync/homelab/` only with trusted workstations. Once
`chezmoi.toml` is present there, `make dotfiles.status` previews a link
from `~/.config/homelab/source` to that directory. Run `make dotfiles.apply`
after checking any existing files and links. Keep `~/.config/homelab/`
itself a private directory. The homelab checkout renders each host's
files into the separate local `hosts/` tree. Use `make config.check HOST=nas`
there with the intended profile name. With a custom `XDG_CONFIG_HOME`,
dotfiles skips the link. Create it under that base or set `HOMELAB_CONFIG`
to the private TOML.

**OpenWrt.** Share the separate Syncthing folder `~/sync/openwrt/` only
with trusted devices. Chezmoi manages one link per project when its
synced directory exists. Wait for synchronization to finish, check
`make dotfiles.status`, then run `make dotfiles.apply`. Check any local
files and links pointing elsewhere before applying. Chezmoi refuses
to replace them. The build tools and VPN client can use existing links
to the synced directories immediately.

| Link under `~/.config/` | Directory under `~/sync/openwrt/` | Files |
|---|---|---|
| `openwrt-buildroot` | `buildroot/` | `config.mk`, `asu.toml` |
| `openwrt-feed-builder` | `feed-builder/` | `config.mk`, `config.yaml` |
| `openwrt-openconnect` | `openconnect/` | `vpn.conf` |
| `openwrt-infra/source` | `infra/` | `chezmoi.toml`, `hosts/<ssh-alias>/` |

With a custom `XDG_CONFIG_HOME`, chezmoi skips these four links.
Set up the same links under that directory. Keep
`openwrt-infra/` itself a real directory so the generated `scripts/`
profiles stay local. For router administration, edit `infra/chezmoi.toml`
in the synced folder. In the `openwrt-infra` checkout on each workstation,
preview with `make config.status`, then run `make config.apply` and
`make config.verify`. These targets use a separate chezmoi source and
ignore `args`, including `--dry-run`. Set `OPENWRT_CONFIG` to select a
different inventory for local profiles and router deployments.

Carry over `DEPLOY_DEST` and any `PUBLISH_DEST` to the corresponding
`config.mk`. A `vpn.conf` beside the VPN scripts overrides the XDG file.
Keep passwords in the password manager and signing keys and VPN sessions
outside the synced folder. The desktop OpenConnect deploy still reads
`openconnect_profiles` from `[data.work]`.

Keep `~/.ssh/known_hosts` local. Sharing stopped on 2026-10-22.
When `UpdateHostKeys` learns additional
host keys, OpenSSH can atomically replace a symlink with a plain file.

For repo-tools, the template links `~/.config/repo-tools` to
`~/sync/work/repo-tools`. Keep release profiles outside this checkout.
A relative `config.yaml` symlink can select a release profile in the same
directory. Check the target after synchronization.

User units under `.config/systemd/user` are enabled by apply itself:
`.chezmoiscripts/run_onchange_after_systemd-user.sh` reloads the user
manager and runs `systemctl --user enable --now` for every deployed unit
that carries an `[Install]` section — the timers, `davmail`,
`goimapnotify`. Units without one (`mbsync.service`, the notify services,
`evolution-alarm-notify`) are started by their timer or by
`sway-session.target` and are left alone, and a session without a user
bus (plain ssh, no lingering) skips the script instead of failing the
apply. The Linux `systemd` deploy also enables selected user timers and
services and removes the old calendar autostart link when calendars are
configured. Run that deploy after applying the user files, with access
to the target user's systemd bus.

`agent-bash-guard` is a `PreToolUse` hook (registered in the merged
`~/.claude/settings.json` and `~/.codex/hooks.json`): it denies a Bash call that pipes a download
into a shell, sets `LD_PRELOAD`/`BASH_ENV` and friends inline, reads a
private ssh key or a credentials file (`.npmrc`, `.aws/credentials`,
`.docker/config.json`), writes inside `.git` by hand, deletes `~` or `/`
recursively, or formats a device. Everything else passes to the normal
permission flow — `sed -i`, `tee`, `find -exec` and `~/.ssh/config` stay
allowed on purpose, since a guard that fires on daily work only teaches
everyone to work around it.

Both agents block access to the paths listed for their OS under
`[data.agents.deny_paths]` in the private `~/.config/chezmoi/chezmoi.toml`.
Claude uses `Read`/`Edit` deny rules and sandbox `denyRead`/`denyWrite` lists.
Codex uses the `dotfiles` permission profile. Both merges preserve local
deny rules. To lift a restriction, move the path from the OS lists to
`retired_deny_paths` under `[data.agents]` and run `chezmoi apply`.
Telemetry, error reporting and feedback prompts are off in both.

Claude prompts before running `go test ...` outside the sandbox. Plain
SSH cannot use the sandbox proxy. To request the same prompt for
`ssh build-host ...`, set `ssh_host = "build-host"` under `[data.agents]`.
Use one literal host or SSH alias. Set its user and port in the SSH
config. Omit the key to remove the managed SSH exception.

The Codex `claude-handoff` skill uses `/tmp/agent` for local exchanges.
Pass the task path once to an open Claude Code session. The managed
[file permissions](https://code.claude.com/docs/en/permissions) allow Claude
to read and write files under that directory, including subdirectories.
A sandbox `allowWrite` entry lets Bash commands publish reports there too.
On macOS both also cover the resolved path `/private/tmp/agent`.
The merge keeps local allow rules and local `allowWrite` entries. It grants
no write access elsewhere and no extra shell access. If a session opened
before `chezmoi apply` still cannot write there, start a new one.

For an open Codex session on another workstation, use
[`codex-ssh-handoff`](home/dot_codex/skills/codex-ssh-handoff/SKILL.md).
Specify the SSH alias and an existing parent directory on the receiving
machine. Pass the first task path to the open session once. Each exchange
includes a standalone Python helper. The recipient can send numbered reports
and wait for follow-ups without installing the skill or applying dotfiles.
The helper does not start sessions or run a background service.

Claude Code may reorder keys in `~/.claude/settings.json`. When the merged
JSON has the same values, chezmoi keeps the original text, including key
order, whitespace and the final newline if present. Changes to managed
values still appear in the diff.

The merge for `~/.codex/config.toml` defaults `model_reasoning_effort` to
`xhigh` only when the key is absent. It keeps the local effort, model,
provider, trusted projects, plugins and other local settings. It sets
`on-request` approval with the `dotfiles` permission profile (workspace
writes, network on), dark syntax highlighting and acknowledgement of the
full-access warning. The merge keeps existing developer instructions
and adds two rules once each. They ask Codex to omit AI attribution in
commits and pull requests unless requested and to clarify the goal,
scope or constraints before starting a new task.
An unchanged configuration keeps its original formatting and comments.
When managed values change, rewriting the TOML drops local comments.

`~/.codex/AGENTS.md` links to the same shared global instructions as
Claude's `CLAUDE.md`. If a machine has an explicit legacy
`sandbox_mode = "read-only"`, the merge stops before granting workspace writes.

The managed config disables shared app-server daemon autostart with
`features.daemon_auto_start = false`. After applying, close existing Codex
clients and run `codex app-server daemon stop` once to stop an already
running daemon. Subsequent CLI sessions run without starting the shared
background server. To bypass a daemon that is still running, use
`codex --no-daemon` (or `codex --no-daemon resume SESSION_ID`). A session
still loaded by another server must be released before it can be resumed
in a separate process.

`features.memories = true` turns on Codex's own memory: it summarises
past sessions and consolidates them into `~/.codex/memories_v2` in the
background. That directory stays local and is not synced, for two
reasons. Codex's memory tools reject symlinked paths. Each machine also
keeps its consolidation state in its own SQLite database, so two machines
writing one synced directory would conflict. Because the sessions
themselves are synced, each desktop builds its own memory from the same
sessions, and the summarising runs, and costs tokens, on each of them.

Codex desktop notifications use `Stop` and `PermissionRequest` hooks.
They report completion or approval needed, without sending conversation
contents or shell commands to the desktop notification. Linux uses
`notify-send`; macOS uses `terminal-notifier` with the same Hero/Glass
sounds as Claude. The native TUI also alerts on approval requests.
The Bash hook uses `jq` and GNU coreutils (`timeout` or macOS `gtimeout`)
to keep delivery within five seconds; delivery errors do not block Codex.

After applying, open `/hooks` in Codex and review/trust the new hook
definitions: Codex skips untrusted hooks; this repo does not bypass that
review. The Bash payload is compatible with Claude's guard, including
commands executed through `exec_command`. See the official
[Codex hooks documentation](https://learn.chatgpt.com/docs/hooks).

The after-apply script installs `caveman@caveman` through Codex's native
plugin manager, without running the Caveman proxy/installer. The caveman
marketplace is not pinned in either agent: it is the default branch at
install time, and neither updates it on its own. Move it with
`/plugin marketplace update caveman` in Claude and
`codex plugin marketplace upgrade caveman` in Codex. Codex cannot change a
marketplace's source in place, so when the one already added differs (an
older pinned ref) the script removes and re-adds it; the plugin stays
enabled and is reinstalled. Its plugin hooks also need `/hooks` review.
Node is required. The Claude `gopls-lsp` plugin and workflow-warning toggle
have no direct counterpart in the Codex configuration checked here and
remain Claude-only; no placeholder settings are added for them.

Taskwarrior splits work, personal and family life by the project a task
belongs to (`work.*`, `personal.*`, `family.*`), with a context per
sphere in `taskrc`: the `read` filter decides what a report shows, the
`write` one stamps the project on whatever is added while that context is
on, so `task context work` is the only thing to remember; `personal` is
the default (`taskrc` itself is created once with `context=personal` and
then left to taskwarrior, which writes the switch into it — the managed
settings are in `chezmoi.rc`, included from there). `personal` also
matches tasks with no project, which is where everything added before the
split still lives. `task context none` shows all three again, and
taskwarrior-tui has the same switch behind its context menu. With no
context on nothing stamps a project, so `default.project=personal` catches
what is added then; a context's `write` filter overrides it.

Keep platform differences in the templates and host-specific values in
maps such as `personal_key_by_host`. If concurrent edits create Syncthing
conflicts, preserve both copies and merge them locally before applying
changes. On a new machine, [restore the private TOML](#bootstrap-of-a-new-machine)
before running any target that reads it.

### Session transcripts (syncthing folder `ai`)

Transcripts are a different kind of data than the memory beside them:
tens of MB each, and a full record of the session — whole file contents,
command output, whatever was pasted. They get their own folder,
`~/sync/ai` (`claude/<project>/<session>.jsonl`), shared only with
selected workstations so `claude --resume` can pick up a session on another
machine. Keep backup hosts out of this folder. The `memory` symlink
inside each project points back into the `dotfiles` folder and is made
per machine by the wrapper, so syncthing ignores it.

The suggested setup disables file versioning for this folder. Growing
transcripts can leave many large, nearly identical copies in
`.stversions` and in filesystem backups. Versioning also retains deleted
sessions. Review the retention and recovery requirements first. To disable
versioning, run `syncthing cli config folders ai versioning type set ""` on
each participating device, replacing `ai` if the folder ID differs.
Syncthing settings are local to each device.

`claude-prune-sessions` and `codex-prune-sessions` open an fzf picker of
all matching sessions, largest first, with project, last modification,
size, ID and conversation title (for Claude its `/rename` title, else the
generated one its own `/resume` shows, else the first prompt; for Codex
the first prompt). There is no age filter or minimum-age exclusion; new
and archived Codex sessions are included too.

```sh
claude-prune-sessions
codex-prune-sessions
codex-prune-sessions --project dotfiles
claude-prune-sessions --dry-run        # select and report without deleting
codex-prune-sessions --json            # list only; no picker or deletion
codex-prune-sessions --json --check-all  # inspect every record, including long transcripts
```

Both tools report unreadable or malformed transcripts on stderr with the path
and, for a bad record, its line number. The picker and JSON list omit those
files. By default they inspect complete records within the first 512 KiB;
a single record larger than that (an inline image) is skipped unchecked,
so the records after it still count.
`--check-all` reads each transcript to the end. To see only diagnostics, run
`codex-prune-sessions --json --check-all >/dev/null` (or the Claude equivalent).

Nothing starts selected. Tab marks/unmarks, Ctrl-A marks all matches,
Ctrl-D clears all marks, and Enter reviews the selection. Enter or a
double-click without marks exits without deleting even the highlighted
row. Escape cancels. After review, deletion requires `y` at a `[y/N]`
prompt; an empty answer cancels. `--days` and `--apply` have been removed.

Both commands recheck the selected files before deleting and skip any
that changed while the picker was open. Claude deletes the selected
transcripts and their session-specific subagent directories, preserving
project memory. Codex uses `codex delete UUID --force` to remove local
history/index state through its native command. Before deletion it checks
that `CODEX_HOME` points to the listed store and that a single file matches
the UUID across active and archived sessions, including conflict copies. As with manual deletion, Syncthing
propagates the removed transcripts, while other machines' local Codex
indexes can retain stale entries. Do not select a session still in use
on either machine.

### Codex sessions in the same `ai` folder

Both agents use a `sync` array and `dir` in the private chezmoi TOML:

```toml
[[data.claude.sync]]
root = "src"
dir = "sync/ai/claude"
memory_dir = "sync/dotfiles/claude"

[[data.codex.sync]]
dir = "sync/ai/codex"
```

Claude's entries select project roots; Codex has one global transcript
tree, so it accepts exactly one entry with `dir` and no `root` filter.
`~/.codex/sessions` and
`~/.codex/archived_sessions` link to the matching directories there.
Authorization, configuration, SQLite databases (including WAL/SHM), prompt
history and the session name index remain local. The existing `ai` folder's
device list and disabled versioning apply to Codex too.

New sessions are written directly into the shared directories through
these links. No migration script runs during `chezmoi apply`.

Before the first apply on a machine, initialize the directories and move
any existing transcripts once, using the `dir` configured above:

```sh
python3 home/dot_local/bin/executable_codex-sync-state ~/sync/ai/codex
# After installation, the same helper is available as codex-sync-state.
```

Run this from the repository root. The helper uses a rename to preserve
open file handles and refuses conflicting directories, links pointing
elsewhere, or moves across filesystems. Reconcile conflicting histories
first. The link templates refuse to replace real local directories or
link to missing shared directories, so a later apply cannot silently
discard transcripts. Machines with working links need no setup again.

Session metadata retains absolute paths from its original machine. The
`~/.local/bin/codex` wrapper adds the native
`tui.resume_cwd="current"` default to interactive `resume`, so start in the
local checkout and use:

```sh
codex resume
# Use the native picker for sessions from every project:
codex resume --all
# Resume the most recently modified session of this project, from either machine:
codex resume --last
# or resume a specific session (UUID is portable; locally assigned names may not be)
codex resume SESSION_ID
```

Without a session ID or `--all`, the wrapper reads active transcript headers
and shows an fzf picker for the current directory. It compares the full
path relative to the user home: `/home/alice/projects/demo` and
`/Users/bob/projects/demo` both match `~/projects/demo`.
Different paths such as `~/work/demo` stay separate; paths outside
user homes match by their absolute path. `--cd` selects a different local
directory, and `--last` chooses its most recently modified transcript.
Archived sessions are excluded; automated sessions require
`--include-non-interactive`. Enter resumes the selected UUID; Escape
cancels without starting a session. The picker requires fzf and shows
the first user message as the title. Transcripts and databases are never
rewritten by the wrapper. Explicit IDs and `--all` use native Codex selection.
Resuming uses the current local checkout.
Explicit `--cd` and `-c tui.resume_cwd='"session"'` still
take precedence. Remote connections and other subcommands pass through
unchanged, including `exec resume`; `/resume` inside an already running
Codex is also native behavior. The real binary can be called directly to
bypass the wrapper. Wait for Syncthing to finish before switching
machines, and never continue the same session on both at once: those are
two writers to the same JSONL. Independent sessions have separate files.
Archiving/deletion moves or removes shared transcripts too; local indexes
on the other machine can temporarily retain stale entries.

The Codex CLI 0.166.0 migration test covered transfer and recall of a short
text conversation on Linux and macOS, including a return to a profile with
older local databases. It did not cover attachments or compacted histories.
When verifying a migration, try a short conversation on each machine and
check those cases separately. Use `codex-prune-sessions` to select Codex
transcripts to remove.

## Private data

Identity (name/emails/signing keys), work and VPS specifics never enter the
repo. Templates guard on machine-local data from
`~/.config/chezmoi/chezmoi.toml`:

```toml
[data.agents]
retired_deny_paths = []
# ssh_host = "build-host"           # optional Claude SSH exception

[data.agents.deny_paths]
linux = ["~/example-private"]
darwin = ["~/example-private"]

[data.work]
name = "Example User"
email = "user@work.example.org"
hosts = []
git_signing_key = "~/.ssh/work"
git_includes = """
[includeIf "gitdir:~/src/work/"]
    path = config.work.inc
"""
okd_url = "https://console.example.org"
okd_user = "example"
okd_api_url = "https://api.example.org"
okd_pass_path = "work/okd"
jira_pass = "work/jira"             # password store entry for the Jira PAT
docker_registry = "registry.example.org"

[data.personal]
name = "Example User"
email = "user@example.org"
aur_email = "aur@example.org"
personal_key = "~/.ssh/personal"
git_hosts = []
git_remotes = ["git@github.com:example/**"]
# Fish and makepkg look for aur and aur-pub beside the dotfiles checkout.
# aur_repo_parent = "/path/to/checkouts"  # override when they live elsewhere

# every ssh host is a table, rendered by private_dot_ssh/private_config.tmpl:
# data.personal.hosts (home LAN), .git_hosts (forges), .oth_hosts,
# data.work.hosts, data.vps.hosts. Hosts that name no key of their own
# are collected into one block that hands them personal_key, so the
# per-host blocks carry only what differs from the ssh defaults.
[[data.personal.hosts]]
name = "router-example"     # the only required field
hostname = "192.0.2.1"      # default to name
user = "admin"              # default: root
port = 2222                 # default: 22
# Omit key to use personal_key. Set key = false to disable public key auth.
# key = "~/.ssh/router"     # pin another key
# agent = true              # use SSH_AUTH_SOCK with that explicit key
extra = ["ConnectTimeout 10"]  # copied verbatim into the block

[data.desktop]
wallpaper_dir = "~/pictures/wallpapers/brave"   # sway bg, swaylock bg, sync script
latitude = "0.00"                               # replace both coordinates for wlsunset
longitude = "0.00"
# Use "make model serial" from swaymsg -t get_outputs for kanshi and Sway.
output_left = "Dell Model SerialLeft"
output_right = "Dell Model SerialRight"
output_samsung = "Samsung SA300 SerialExternal"  # single external display
traffic_url = "https://example.org/traffic.xml"  # regional traffic XML feed, waybar module
traffic_map_url = "https://example.org/map"      # map page opened on click

[data.idle]  # Sway, in minutes
lock_minutes = 5
screens_off_minutes = 10
suspend_minutes = 30

# To enable the desktop notify client, set the Apprise endpoint.
# [data.notify]
# url = "https://notify.example.org/notify/example"

[data.jetbrains]                                # see JetBrains vmoptions
options = ["-XX:MaxRAMPercentage=50"]           # verbatim vmoptions lines
```

Keep the personal and desktop settings, plus idle timeouts on Linux.
Use empty arrays for unused SSH host lists. The work table is optional.
Without it chezmoi skips
`.config/git/config.work.inc` (see `home/.chezmoiignore`).

pyinfra reads the same file (`util.chezmoi_work_data`, `util.chezmoi_infra_hosts`):
vpn profiles come from `[data.work]`, and real inventory hosts (names, disk
ids, MACs, hosts entries) from `[[data.infra.linux]]` — `infra/linux.py` keeps
only `@local` and builds `--limit` groups from each entry's `group` key.

## Bootstrap of a new machine

1. Install the [platform prerequisites](#one-time-operations) and confirm
   the hostname. Run the following commands as the target user from the
   repository root. On macOS, use `gmake` if GNU Make is installed under
   that name.
2. On a minimal Arch installation, install Syncthing and pair this machine
   with a device that has the shared folders. Let Syncthing finish receiving
   the [shared state](#shared-state-syncthing-folder-dotfiles) and the
   required password stores. For a new profile, prepare the
   private TOML using the examples above. Review any existing local file
   or broken link before proceeding. **Only for a missing config path**,
   create the same link that chezmoi will manage.

   ```sh
   mkdir -p "$HOME/.config/chezmoi"
   test -s "$HOME/sync/dotfiles/chezmoi/chezmoi.toml" &&
     ln -s "$HOME/sync/dotfiles/chezmoi/chezmoi.toml" "$HOME/.config/chezmoi/chezmoi.toml"
   ```

3. Check access to any required password store and review the SSH key
   selection. For `passp`, install `pass` and check the personal store in
   `~/sync/pass`.
   If Codex sync is enabled, [initialize its directories](#codex-sessions-in-the-same-ai-folder)
   before the first apply, including on a machine without local sessions.
4. Review the one-time requirements for each selected pyinfra deploy.
   Preview it with `args="--dry"` as shown in [Usage](#usage), then run
   without that argument when ready. Install packages before applying
   user files. Defer deploys that require these files until after step 5.
5. Check `make dotfiles.status`. Inspect differences locally since rendered
   files can contain secrets. Run `make dotfiles.apply` interactively in
   the target user's login session and check status again. On Linux,
   check `systemctl --user --failed` and `systemctl --user list-timers --all`.

## Layout

```
home/                  # chezmoi source dir
infra/
├── linux.py           # Linux inventory
├── macos.py           # macOS inventory
├── group_data/        # defaults per group
├── deploys/           # one file per system task
├── templates/
│   ├── etc/           # fixed destinations under /etc
│   ├── usr/local/bin/ # fixed system scripts
│   └── ...            # shared templates for variable destinations
└── util.py            # file_paths, template_paths, block_with_diff,
                       # sudoers_template (visudo-checked staging install),
                       # chezmoi.toml readers
```

Many Jinja2 templates come from the original Ansible roles with minimal
changes. For a fixed destination, mirror its absolute path under
`infra/templates/`. The Make targets run pyinfra from `infra/`.

- `files.put` with `**file_paths('/etc/iwd/main.conf')` copies
  `infra/templates/etc/iwd/main.conf` verbatim.
- `files.template` with `**template_paths('/etc/docker/daemon.json')` renders
  `infra/templates/etc/docker/daemon.json.j2`. For sudoers, pass the final
  path to `sudoers_template` the same way so it can validate the staged
  file with `visudo` before installation.

Keep explicit `src` and `dest` for names or directories that depend on the
host, profile or mount. For example, `network/unit.network.j2` supplies
each configured systemd network file. OpenConnect, pacman hooks and
Snapper also reuse templates this way. Deploys choose which files to
install and set their modes. Adding a file to the tree alone has no effect.

The offline deploy test in `make test` checks source paths for Linux and
macOS and the sudoers staging commands using sample host data and mocked
pyinfra operations.

## Lint, test, CI

`make lint` runs ShellCheck on shell scripts in `home/dot_local/bin`,
`install/` and `scripts/`, the Bats tests and the SketchyBar plugins.
The plugins use a temporary copy of their environment rendered by chezmoi.
`make lint.fish` checks each Fish file and both Linux and macOS template
variants with synthetic settings and no shell startup files. Ruff checks
Python files, including tests and scripts with a Python shebang. The
pre-commit hooks run via `uvx pre-commit` and include Gitleaks.

`make test` runs offline Bats and Python `unittest` suites in `tests/`.
The bootstrap tests use chezmoi and jq to render the example profile for
Linux and macOS in a temporary home. They check the result without applying
it. `make test.bats` uses GNU coreutils and a simulated rsync to check
copy verification, symlink handling and layout record failures.

CI (`.github/workflows/ci.yml`) runs both on pull requests and pushes to
`main`. Renovate updates actions, hooks, Ruff and pre-commit. For both
ShellCheck and chezmoi it updates the version and the SHA-256 checksum
of the Linux amd64 archive together.

`make lint.ruff` uses the pinned Ruff version from the Makefile and
automatically includes tracked and untracked, non-ignored Python scripts.
Its Bash runner lives in `scripts/lint-python.sh`; `install/` holds installation
and recovery tooling.
Python logic used by chezmoi templates lives in regular `.py` helpers;
the templates themselves are shell wrappers. A new Python-shebang `.tmpl`
fails the check rather than silently escaping lint. Vendored `ps-mem.py`
keeps explicit style/compatibility exceptions; its error checks remain on.

## One-time operations

Bootstrap, before the first deploy on a machine:

* Use Python 3.14 or newer for the workstation scripts, tests and pyinfra.
  Check `python3 --version` and the interpreter of any isolated tool.
  CI tests the minimum supported Python version.
* Install chezmoi with pacman on Arch Linux or Homebrew on macOS.
* On Arch Linux, install [pyinfra from the AUR](https://aur.archlinux.org/packages/pyinfra).
  The minimal package set includes Git and base-devel. Build the AUR
  package with `makepkg` or set up an AUR helper first. The commands
  `yay -S pyinfra` and `yay -Syu` assume yay is already installed. When
  switching from uv, check `/usr/bin/pyinfra --version` before running
  `uv tool uninstall pyinfra`. Use `type -a pyinfra` to check which
  executable the shell finds first.
* On macOS, use `uv tool install --python 3.14 pyinfra` for a new tool
  environment. Updating the system Python leaves an existing uv tool on
  its original interpreter. To move it, check `uv tool list` and preserve
  any extras or version constraints. For a standard installation run
  `uv tool install --reinstall --python 3.14 pyinfra`, then verify
  `pyinfra --version` and `env "$(uv tool dir)/pyinfra/bin/python" --version`.
  For routine updates use `uv tool upgrade pyinfra`.

### Workstations previously managed with Ansible

After checking each replacement, compare the original files with the
active configuration before removing obsolete entries.

* Check for old `# ANSIBLE MANAGED BLOCK` markers and duplicate entries in
  `/etc/pacman.conf` (NoExtract and the Sublime Text repository), `/etc/hosts`
  and `/etc/fstab` (archive mount). Preserve any settings still in use.
* Check the work Git identity in a work checkout with
  `git config --show-origin --get user.email`. Retire the previous include
  only after verifying `~/.config/git/config.work.inc`.
* On macOS, check that `okd-token.sh` and your `vpn-*.sh` profiles resolve
  to the copies under `~/.local/bin`. Retire the corresponding legacy
  scripts under `/usr/local/bin` individually.

### Per-host requirements

* **btrbk** — before deploying, check the configured source and target mounts.
  * `pacman -S btrbk`
  * snapshot dir subvolume must exist:
    `btrfs subvolume create /.btrfs_pool/@btrbk_snapshots`
  * Set `archive_mount` to the configured mount point. Verify the mounted
    device with `findmnt --mountpoint "$archive_mount"` before creating the
    required destination directory with `mkdir -p "$archive_mount/home"`.
  * ssh target (if enabled): `ssh-keygen -t ed25519 -N '' -f /etc/btrbk/ssh/id_ed25519`
    and authorize the pubkey on the receiver (`ssh_filter_btrbk.sh` forced command)

  after:
  * config sanity + planned actions: `btrbk -n run`
  * first snapshot: `systemctl start btrbk-snapshot.service`, then
    `btrbk list snapshots`
  * transfer: plug the archive disk (udev pipeline runs `btrbk resume usb`,
    then an unfiltered `btrbk prune`: the only run that sees both targets and
    so the only one that deletes old snapshots) or run
    `btrbk resume` by hand, then `btrbk list backups`
  * the same hook scrubs the disk (`btrfs-scrub@.service` from btrfs-progs)
    when the last finished scrub is older than `scrub_every_days`, then
    powers it off: wait for `journalctl -u udev-rule-archive-usb-hdd.service`
    to say `Deactivated successfully` before pulling it. Errors keep the
    scrub unit failed, `failed-units-notify` shows it in mako.
  * timer armed: `systemctl list-timers btrbk-snapshot.timer`;
    log: `/var/log/btrbk.log`
* **thinkbook-fanctl** — the Waybar temperature action was tested on a
  Lenovo ThinkBook 16 G6+ AHP (21LG, BIOS NLCN37WW). Run `make install`
  in the utility checkout before applying. Verify with
  `sudo -- "$HOME/.local/bin/thinkbook-fanctl" status --json --brief`.
  Clicking the temperature opens Foot and requests one status sample
  showing the control mode and each fan's current and target RPM. Press
  Enter or Escape to close the window.
* **backup-boot** — before (hosts with `bootmirror_mountpoint`): prepare the
  mirror stick, see below
* **storage-health** — before: `pacman -S smartmontools` (deploys only
  configure, packages are installed by hand)
* **systemd** — before: `pacman -S power-profiles-daemon pacman-contrib
  yubikey-touch-detector`
* **nftables** — inbound firewall; extra holes go to `nftables_open_tcp` /
  `nftables_open_udp` in host or group data
* **battery** / **docker** — set `conservation_users` and `docker_users` in
  the host's `[data.infra.linux.data]` table. Verify the sysfs path
  `conservation_node` on each supported machine.
* **bluetooth** — before: `pacman -S bluez bluez-utils`
* **keyring** — before: `pacman -S gnome-keyring libsecret`; takes effect on
  next tty login (PAM unlocks the default keyring with the login password)
* **pam** — install `pam-u2f` and check the existing registrations before
  enabling authentication. Keep a working login open for testing. If
  `~/.config/Yubico/u2f_keys` is a managed link, restore its synchronized
  target and inspect the registrations first. For a new registration,
  generate the first line with `pamu2fcfg` and append each additional key
  with `pamu2fcfg -n`. Assemble the record in a fresh private file and
  review it before merging it into the shared target. Never truncate an
  existing registration file.
* **look** (chezmoi) — Tokyo Night Storm everywhere: the GTK theme is the
  package above, the terminal side comes from `folke/tokyonight.nvim`
  `extras/` at `cdc07ac` (2026-03-24), vendored next to each config
  (foot, fuzzel, zathura, zellij `themes/`, fish `conf.d/`, tmux, yazi,
  aerc `stylesets/`, delta, alacritty, eza, btop, sublime) and pulled
  in with the app's own include. The extras lag behind the apps: foot
  (`[colors-dark]`, cursor in it) and yazi (`url` in filetype rules)
  are adapted, each says so in its header; the Vimium CSS, pasted by
  hand into the extension, lives adapted in `~/sync/dotfiles/vimium`.
  The hand-written configs (waybar, sketchybar,
  mako, swaylock, sway borders, the status scripts) take their colours
  from `[theme]` in `.chezmoidata.toml`. To move to another variant:
  swap the vendored files and the `[theme]` block, nothing else names
  a colour
* **sway session** (chezmoi) — Sway starts from tty1 and uses
  `systemd-logind` with `polkit` for access to graphics and input devices.
  Keep the `seatd` package for `libseat`. The systemd deploy disables and
  stops `seatd.service`. If Sway still uses that daemon, log out of Sway
  before running the deploy from another TTY.
  Packages include `kanshi` (output profiles),
  `swayidle`/`swaylock`, `waybar`, `mako` (no sound of its own: its
  `on-notify` plays the freedesktop theme through `pw-play`,
  `sound-theme-freedesktop` — `message.oga` by default, the instant-message
  one for mail, `bell.oga` for critical, nothing in dnd except critical),
  `fuzzel`, `swayimg` (images, Wayland-native, every format decoded by
  its own libraries so no GdkPixbuf loaders; `swayimg/init.lua` takes
  the colours from `[theme]`), `sway-contrib`
  (grimshot), `wlsunset`, `tesseract` + `tesseract-data-eng`/`-rus`
  (OCR bind), `gpu-screen-recorder` (both recorders: `screen-record` for
  planned recordings, `--audio` = what the apps play plus the mic in
  one track; `screen-replay` keeps the last minute of the focused
  monitor in RAM and `$mod+r` saves it after the fact; `wf-recorder`
  is no longer needed), `wtype` (synthetic keystrokes, what an agent uses to drive
  a picker or dialog while checking a change — see AGENTS.md), `glow`
  (Markdown in the terminal, `glow/glow.yml`), `gum` (prompts and
  pickers for terminal-side scripts, coloured from `[theme]` in fish
  `conf.d/gum.fish`), AUR `forgit` (git through fzf in the shell: `ga`,
  `glo`, `gd`, `gcb` ...; its aliases and fzf keys are a cheatsheet,
  `forgit-bindings`, built from the installed plugin and README; brew on
  the mac, sourced from config.fish there). The `$mod+i` cheatsheet
  picker also has `scripts-sheet` (every script in `~/.local/bin` with
  the first line of its header and its usage line), `fish-sheet`
  (abbreviations live, the functions with their descriptions, fzf's
  keys) and `task-sheet` (reports and contexts as taskwarrior reports
  them) — all read from what is installed. The `nvim -d` entry
  (`nvim-diff-sheet`) lists Neovim's built-in diff keys, including how
  to get and put changes by buffer number in a three-way merge.
  `cliphist` (clipboard history, text and images: two `wl-paste --watch`
  execs in the sway config feed it, `$mod+c` is `clip-history`, the
  list through `menu-pick`; `pass -c` goes through `pass-scrub`, which
  takes the secret out of the history again, and KeePassXC's copies
  carry the password-manager hint cliphist honours; on the mac the
  history is Raycast's, `ctrl-cmd-c`, with Alacritty on the command's
  disabled-apps list by hand since pbcopy sets no concealed type),
  `satty` (screenshot annotation: `$mod+Ctrl+Shift+p` picks an area
  and opens it in satty floating, arrow tool first, the palette from
  `[theme]` in `satty/config.toml`; Enter copies and saves; the mac's counterpart
  is `screenshot-mac annotate`, the capture opened in Preview for its
  Markup toolbar), `otf-font-awesome` +
  `ttf-roboto` (waybar font stack),
  `udisks2` (usb-storage waybar module), `zathura` +
  `zathura-pdf-mupdf` (the viewer `application/pdf` opens in: vim keys,
  and `recolor` inverts the page rather than dimming the window. The
  backend is a separate package, required to display PDFs). On the
  reference desktop, installing sioyek would also have pulled in about
  250 MB of Qt6 packages.
  Before the first apply, generate
  the locale the waybar clock names (`en_DK.UTF-8`: English with ISO dates
  and a Monday-first week, which is what the `%V` week number counts) —
  `sudo sed -i 's/^#en_DK.UTF-8 UTF-8/en_DK.UTF-8 UTF-8/' /etc/locale.gen
  && sudo locale-gen`; without it waybar disables the whole clock module
  with `locale::facet::_S_create_c_locale name not valid`, and a running
  waybar needs a restart rather than a reload to see a locale generated
  under it. The systemd deploy enables the failed-units notifier timer.
  Apply the user files first so the unit files exist. The GTK theme is
  Tokyo Night Storm from the companion `aur` repository
  ([`aur -S tokyonight-gtk-theme-storm-git`](#local-aur-packages) in Fish),
  named in `[gtk]` of `.chezmoidata.toml` — the settings.ini of both GTK
  versions, the libadwaita links in `gtk-4.0` and the dconf side
  (`gtk-settings.sh` runs gsettings for theme, icons and prefer-dark)
  all follow from there

* **mail / calendar** (chezmoi) — packages: `aerc isync notmuch pass w3m
  dante khal vdirsyncer python-aiohttp-oauthlib keyutils`, AUR: `davmail
  oama cyrus-sasl-xoauth2` (the last two for Google mail over XOAUTH2 —
  the default for Google accounts, app passwords are legacy). Accounts
  are data-driven from `[data.mail]` / `[data.cal]` in the private
  chezmoi.toml — schema in the headers of `isyncrc.tmpl` and
  `vdirsyncer/config.tmpl`. Secrets live in pass: `passp` (personal store,
  `~/sync/pass`) and `passw` (work store, `~/sync/work/pass`); the shared
  Google OAuth client sits at `oauth/google/client-id` / `client-secret`
  (used by vdirsyncer directly and mirrored into oama's config). Apply
  enables the units itself (see below), goimapnotify among them: IMAP
  IDLE push, new mail starts mbsync.service at once and the timer stays
  as the fallback. Sending goes
  through `msmtp` (package) via the vendored `msmtpq`: a failed send is
  queued under `~/.local/state/msmtpq/queue`, retried by mbsync.service
  and counted in the waybar mail module until it leaves; sends are
  logged to the journal (`journalctl --user -t msmtp`). Then
  a one-time `oama authorize google <email>` per Google mail account and
  `vdirsyncer discover` (browser OAuth per google calendar), then
  `systemctl --user enable --now vdirsyncer.timer`. Address completion in the composer
  (`mail-addr`, aerc's `address-book-cmd`) reads the table that
  `maildir-rank-addr` (AUR) builds from the maildir, so the people written
  to most and most recently come first instead of alphabetically, rebuilt
  twice a day by its timer. Without
  the package the script falls back to a notmuch query, and either way the
  Exchange address list (`ewsctl contacts`) is appended for colleagues
  never written to, cached per query for a week because it costs ~2 s.

### Mail password rotation

The mail and calendar timers read secrets through `pass-cache`: a kernel
user-keyring cache in front of pass, so the gpg pinentry does not show up
on every 5-minute sync. The 24h TTL slides on every hit, so an entry the
timers keep asking for expires only after the machine has been off; pass
remains the only source of truth — the cache never touches disk and dies
with the session.

On the Mac the same `pass-cache` keeps its copies in the login keychain
(no kernel keyring there), which does touch disk and survives a reboot:
the expiry is stored with each item, a stale hit counts as a miss, and
`Library/LaunchAgents/com.user.pass-cache-purge.plist` runs
`pass-cache purge` hourly to delete what nobody asked for within the day.
`jira-status` in SketchyBar also uses this cache.

After a password change, update local clients with the following commands.

```sh
pass-rotate mail/work          # the entry is already updated in pass
pass-rotate -i mail/work       # `passw insert -f mail/work` first
pass-rotate -n mail/work       # plan only: "would run: ..."
```

It finds the entry's store (work, then personal), flushes the cache
(`pass-cache drop`), restarts goimapnotify (its IDLE session was logged in
with the old password), runs `mbsync -V` on the account's channels and
`vdirsyncer discover` + `sync` on its pairs once — the check that the new
password works; discover because vdirsyncer's saved collections carry a
hash of the storage config with the fetched password in it, and sync
refuses with "Detected change in config file" until it is redone — and
lists the readers that pick it up on their next call (msmtp,
ewsctl). Who uses the entry is found by its name in the rendered configs,
so the script knows no accounts. An entry on the `pass-rbw-sync` list is
pushed to Bitwarden too (needs an unlocked rbw). Only this machine is
touched: a router or another host that reads the entry is a separate step.
Evolution is out of reach: it keeps its own copy in gnome-keyring and
asks for the new password on its next start, the script only reminds.

On macOS, `pass-rotate` drops the keychain copy and lists readers such
as `jira-status`. It skips mail clients without local configs. If `rbw` is
unavailable, push the Bitwarden entry from a machine that has it.

Clear stale cached credentials promptly on each machine. The mail and
calendar timers repeat every 5 and 15 minutes respectively. During a
rotation shorter than five minutes each periodic timer can fire once.
Push events and other clients may trigger additional attempts, so check
for failures. `pass-cache drop` without an entry flushes the whole cache.

### Mail account changes

The first `[[data.mail.accounts]]` entry is the primary identity: notmuch
`primary_email` (the rest become `other_email`) and the aerc tab active on
start. Semantically it barely matters — aerc picks From per account on its
own — so order the accounts by daily use and reorder freely; `chezmoi
apply` regenerates everything, mail and tags untouched.

Replacing an account (job change): swap its blocks in the private
chezmoi.toml (`[data.mail]` / `[data.cal]`, new `davmail_url`), rotate the
pass entries (`passw insert` new, `passw rm` + `pass-cache drop` old),
`chezmoi apply`. Templates never touch data of removed accounts — clean up
by hand: `~/.unbacked/mail/<name>` (or keep it as a dead folder, notmuch
keeps indexing it), `~/.local/share/calendars/<name>` plus its vdirsyncer
status, then `notmuch new` and `vdirsyncer discover`. Revoke the oama
token if the account used one.

### Mail / calendar FAQ

* **How do I add a mailbox?** One `[[data.mail.accounts]]` block in the
  private chezmoi.toml + `passp/passw insert mail/<name>` + `chezmoi
  apply`. Commented examples for every kind sit at the bottom of the toml.
* **How do I find the davmail url?** `curl -sk -o /dev/null -w
  '%{http_code}' https://<owa-host>/EWS/Exchange.asmx` — 401 means the
  endpoint exists, use that url. 404 — ask autodiscover, or hand davmail
  the plain OWA url and let it resolve.
* **Several Exchange accounts?** Same server — just more `kind =
  "davmail"` accounts, credentials are per IMAP login. A second server
  needs a second davmail instance (own ports and properties file) — not
  wired up, extend when it actually happens.
* **Google mail — OAuth or app password?** OAuth: `kind = "gmail-oauth"`
  (XOAUTH2 via oama, browser login once — works for personal accounts and
  Workspace behind SSO alike; app passwords are legacy at Google). `kind =
  "gmail"` with an app password stays as the low-ceremony fallback. One
  OAuth client serves every account — tokens are per account (oama's own
  store for mail, `~/.local/state/vdirsyncer/token_<name>` for calendars);
  enable both Gmail API and Calendar API on the client.
  `admin_policy_enforced` means the Workspace admin blocks unverified
  OAuth apps — that account then needs an admin-approved client (per-
  account client override: not wired up, extend when it happens).
* **Why does only the first line of a pass entry get used?** pass
  convention — password first, metadata below. Everything down the chain
  (pass-cache, okd-token, vpn.sh) trims to line one on purpose.
* **Pinentry on every sync?** It shouldn't be: `pass-cache` keeps decrypted
  first lines in the kernel keyring, and every hit pushes the day-long
  expiry out. One pinentry after boot, silence after. gpg-agent TTLs stay
  short on purpose, so interactive gpg (commit signing) still asks.
* **Timers auth-fail after a password change?** Check for stale credentials
  and run `pass-rotate` for the updated entry. Use `pass-cache drop` to clear
  the cache when needed.
* **Meetings vs khal?** khal is the fast local view and personal events;
  anything with attendees, invitations or recurring-exception edits goes
  through Evolution (EWS handles iTIP, CalDAV via davmail does not).
* **Why is the maildir under `~/.unbacked`?** Gigabytes, churns every 5
  minutes, fully re-syncable from the servers — snapshot noise. OAuth
  tokens and calendars stay backed: tokens need a browser to recreate,
  calendars must stay consistent with their sync status.

### pass into Bitwarden

Some passwords have to exist outside the terminal — the phone, a browser on
someone else's machine. `pass-rbw-sync` pushes a hand-picked subset of the
stores into Bitwarden through `rbw` (package `rbw`, the unofficial Rust
client — one agent, no Node startup cost per call; `jq` for the comparison):

```sh
rbw config set email <address> && rbw register && rbw login
pass-rbw-sync -n                 # dry run: would create / would update / unchanged
pass-rbw-sync                    # ~/.config/pass-rbw-sync.list
pass-rbw-sync ~/.config/other.list
```

`rbw` asks for the master password through a pinentry; `pinentry-pass`
is one that reads it from pass instead (`sync/bitwarden.com` in the
personal store by default, `PINENTRY_PASS_ENTRY` / `PINENTRY_PASS_CMD` to
change), so unlocking costs a gpg prompt at most, and gpg-agent caches
that one:

```sh
rbw config set pinentry ~/.local/bin/pinentry-pass
```

Only the "Master Password" prompt is answered that way. `rbw login` also
asks for the second factor (rbw never asks the server to remember the
device, so every login does), and `rbw register` for the API key; those
prompts `pinentry-pass` asks a human: under sway a fuzzel line with the
input visible (a code is no secret while it is typed; Esc cancels), on
macOS an AppleScript dialog with a text field, elsewhere the real pinentry
(`/usr/bin/pinentry` or brew's `pinentry-mac`, `PINENTRY_PASS_FALLBACK` to
change) with the same options and texts, its answer relayed. A login
is only ever needed when the refresh token
dies — Bitwarden answers `invalid_grant`, which rbw 1.15 reports as
`failed to parse JSON: missing field access_token` — and then it is
`rbw purge && rbw login && rbw unlock`.

Which entries travel is data, not a hand-written file: `[[data.rbw.entries]]`
in the private chezmoi.toml renders `~/.config/pass-rbw-sync.list` (schema in
the header of `private_pass-rbw-sync.list.tmpl`, commented example at the
bottom of the toml). Without the table the list is not created at all
(`home/.chezmoiignore`) and the script only runs against a list passed as an
argument.

The store is per entry, not per run: `cmd` is the command the entry is read
with — `passp` (default), `passw`, or plain `pass` against whatever
`PASSWORD_STORE_DIR` says — and it also picks the Bitwarden folder: `passp`
entries land under `personal/`, `passw` under `work/`, and the entry's pass
directory becomes the subfolder (`bank/paypal.com` → `personal/bank`), so
the store's layout carries over. `folder` overrides the subfolder (`"-"`
for the root itself), roots are overridable with `[data.rbw.folders]`.
Site-as-directory entries (`oth/example.org/password`) want `name` and `folder`
spelled out, or the item is called `password`. Name, user and folder together identify an item, so
`GitHub` in both stores stays two items. Username and URIs come from the
pass entry itself — `login:` (`user:`, `username:`, falling back to
`email:`) and every `url:` (`uri:`) line, any case — so browser and phone
autofill work; `user` and `uri` in the toml override them. TOTP and custom
fields stay behind: rbw cannot write them. Whether work credentials belong in a personal vault is a
policy question, not a technical one.

The sync is one-way and pass wins: each run overwrites the Bitwarden copy, so
an edit made in the web vault is lost on the next run. Items whose password
and note already match are skipped, so a run costs nothing on the other
clients. `rbw edit` can only replace the password and the note — username,
URI and folder are set once when the item is created (and TOTP secrets never
travel), so a changed user or folder means removing the item in Bitwarden
and letting the next run recreate it. Items under `personal/` or `work/` that
no list line claims are printed as `extra` at the end and left alone; an
ambiguous match aborts the run rather than creating a duplicate. There is no
timer: `rbw unlock` wants a human, and this is a rotate-time action anyway.

### Car status in the bar

`starline-status` shows the alarm and car state from the StarLine cloud in
waybar (`custom/starline`, read only: lock icon armed/disarmed, warning
icon while an alarm zone is triggered, the details in the tooltip; click
opens the last position on a map, right click the web cabinet). It speaks the developer.starline.ru API, so
it needs an application registered at https://my.starline.ru/developer
and the StarLine ID login, both in pass; `[data.starline]` in the private
chezmoi.toml names the entries and renders
`~/.config/starline-status/config.toml` (nothing renders without it):

```toml
[data.starline]
app  = "car/starline.ru/app"        # password: app_secret, "login:" line: app_id
user = "car/starline.ru/password"   # password: StarLine ID password, "login:" line: phone or email
cmd  = "passp"                      # optional, the pass command the entries are read with
```

```sh
starline-status login    # once per new place: the server sends an SMS code
starline-status          # what waybar runs; hidden without the config
starline-status raw      # the device json, for new tooltip fields
```

The session cookie and the long-lived slid token live in
`~/.local/state/starline-status/`; the daily cookie expiry is renewed with
the token alone, so pass/gpg is only touched on a full login. The module
shows a warning and asks for `login` when even that fails. Needs
`python-httpx`.

The account gets about 1000 API calls a day; past that every call answers
429 "Exceeding limit" until the window rolls over. The module then keeps
showing the last good state (cached in the same directory) with a
warning and makes no further calls that tick — a 429 is never taken for
a lost session, since the renew and login it would trigger only burn more
quota. Budget at the 5-minute interval: one call per tick, plus the OBD
block (fuel, mileage, DTC) every three hours, about 300 a day.

### Boot mirror stick

The `96-bootmirror.hook` copies `/boot` to a secondary bootable drive
after transactions that update it. The partitioning commands below
**erase the selected drive**. Only use them to initialize a new mirror.
Identify the device with `lsblk -o NAME,SIZE,MODEL,FSTYPE,MOUNTPOINTS`
and replace both example paths. To recover from an existing mirror,
skip partitioning and formatting.

```sh
sudo pacman -S --needed dosfstools
sudo parted /dev/sdX --script mklabel gpt mkpart ESP fat32 1MiB 100% set 1 esp on
sudo mkfs.vfat -n BOOTMIRROR /dev/sdX1

sudo mkdir -p /boot-mirror
# fstab entry, UUID from `lsblk -f /dev/sdX1`; noauto+automount so an absent
# stick never blocks boot and the hook mounts it on demand
# UUID=XXXX-XXXX  /boot-mirror  vfat  rw,noauto,x-systemd.automount,x-systemd.idle-timeout=1min,fmask=0022,dmask=0022  0 0
sudo systemctl daemon-reload

# Access both mounts to trigger automount, then verify both sources.
ls /boot/ /boot-mirror/
findmnt --mountpoint /boot
findmnt --mountpoint /boot-mirror
# Only proceed if the correct FAT filesystems are mounted and /boot is current.
sudo rsync -rtn --modify-window=1 /boot/ /boot-mirror/  # preview
sudo rsync -rt --modify-window=1 /boot/ /boot-mirror/   # initial sync
```

Then verify the machine actually boots from the mirror once (firmware boot
menu; limine is picked up via the `EFI/BOOT` fallback path rsync carries
over). Add `nofail` to the `/boot` fstab options so booting from the mirror
does not drop to emergency when the primary stick is dead — the failed
`boot.mount` is surfaced by the `failed-units-notify` user timer instead.

### Flatpak bundles outside Flathub

Some apps are not on Flathub and come as a `.flatpak` bundle from a
project's releases (AyuGram, `com.ayugram.desktop`, from the CI-only fork
`0FL01/AyuGramDesktop-flatpak` that builds every upstream tag). A bundle
carries no repo URL, so `flatpak update` only ever touches its runtimes
and the app stays put until a newer bundle is installed over it. Two
scripts, both linux-only, handle that by hand — no timer, the diff is
meant to be read first:

* `flatpak-bundle-update [-y] [APP-ID | FILE.flatpak | URL]`. Each such
  app has `~/.config/flatpak-bundles/<app-id>.conf` (shell variables,
  documented in the AyuGram one): the releases API that publishes the
  bundle (GitHub shape, which Gitea/Forgejo/Codeberg share), a sed
  expression turning the tag into the version, the asset glob and an
  optional changelog URL. With an app id the script finds the newest
  release, downloads the bundle once into `~/.cache/flatpak-bundles`
  (checked against the asset size the API reports), prints the release
  notes, the changelog entries since the installed version and the
  bundle diff, and installs on a `y` with `sudo flatpak install FILE`
  (`-y` skips the question). sudo because the system scope goes through
  polkit's `install-bundle` action, `auth_admin` by default, and the sway
  session runs no polkit agent that could ask — runtime updates are
  `yes` for an active user and pass without it, a bundle fails with
  `InstallBundle not allowed for user`. With a file or URL it
  does the diff-and-ask for that bundle, whatever its source. Without
  arguments it prints one line per conf (installed version, newest,
  state) and offers to go through the pending updates one by one the
  same way. The report is coloured through delta and paged like a git
  diff. A running app keeps the old version until restarted.
* `flatpak-bundle-diff [-v] FILE.flatpak` is the generic half: it unpacks
  the bundle into a scratch ostree repo next to a copy of the installed
  commit (the system repo is world-readable) and shows the sandbox
  metadata as a diff — runtime, permissions, D-Bus policy — and the
  changed files the way yay shows a PKGBUILD: text ones (metainfo,
  appstream, the flatpak-builder manifest) as unified diffs, gzip and
  XML/JSON unpacked and pretty-printed first, binaries with their sizes;
  `-v` adds the locale/icon noise. Nothing is installed and no prompt
  appears.

Such bundles are unsigned (`gpg-verify=false` on the remote the bundle
creates), so the trust is in the release page alone. A new machine
installs the first bundle by hand (`sudo flatpak install FILE.flatpak`,
the file via `flatpak-bundle-update URL`), the conf covers the updates.

### Browser for links from AyuGram and Obsidian (Linux/Sway)

The default handler for `codex://` links in `mimeapps.list` is
`chatgpt.desktop`.

HTTP and HTTPS in `mimeapps.list` go through `browser-dispatch`: Brave
when the focused Sway window has app ID `com.ayugram.desktop` or
`md.obsidian.Obsidian`, Helium otherwise (also when Sway cannot be
queried). Obsidian is the native package and reaches the dispatcher
through `xdg-open`, so no plugin is needed. AyuGram is a Flatpak;
the OpenURI portal launches the browser without passing along the
source app, and its HTTP(S) handling prefers the system default over
the per-app choice in `desktop-used-apps`. The dispatcher therefore
uses focus as a heuristic: switching windows before it runs can send
an AyuGram link to Helium, and a background app opening a link while
AyuGram is focused will use Brave. No AyuGram restart is needed after
`chezmoi apply`.

### Claude Code state shared between machines

Claude Code keeps sessions (`--resume`), auto memory and todos per project
under `~/.claude/projects/<name>`, and derives `<name>` from the absolute
working directory, so the same checkout gets a different name on every
machine. `~/.local/bin/claude` (a wrapper in front of the real binary,
rendered only when `[[data.claude.sync]]` entries exist) names the project
after its path relative to the root's parent instead
(`~/src/work/acme/app` -> `src-work-acme-app`) and points that name at
`<dir>/<name>` inside the entry's syncthing folder (and the auto memory at
`<memory_dir>/<name>/memory`, linked in), so the state follows the
project. Directories outside the roots are untouched. The wrapper has
to set `CLAUDE_CONFIG_DIR`, which also moves the global config (login,
onboarding, per-project trust) to `~/.claude/.claude.json`; that path is
kept as a symlink to `~/.claude.json` so nothing asks to log in twice.

Sharing another tree takes one entry in the private chezmoi.toml, which
is itself synced, so it is written once and not per machine:

```toml
# paths relative to $HOME
[[data.claude.sync]]
root = "src"                        # the whole tree, at any depth below it
dir  = "sync/ai/claude"             # transcripts (selected workstations)
memory_dir = "sync/dotfiles/claude" # auto memory (every device); defaults to dir
```

A root covers everything under it, so `~/src` is one entry rather than one
per checkout; further entries are for trees elsewhere (notes, vaults) or
for one that needs different folders. A root that does not exist on a
machine simply never matches there. The project name is the path from the root's *parent*, so
`~/src/work/acme/app` becomes `src-work-acme-app` and each directory you
start claude in is its own project, exactly as Claude Code splits them by
absolute path.

Then `make dotfiles.apply` on each machine — that is what re-renders the
wrapper — and move whatever state Claude already keeps for that tree,
before the first run there (the wrapper refuses to run while a real
directory sits where its symlink goes). A checkout at `~/src/foo/bar`
becomes `src-foo-bar`: the path relative to the root's *parent*, slashes
turned into dashes, while the old name is the absolute path the same way:

```sh
name=src-foo-bar; old=~/.claude/projects/-home-me-src-foo-bar
mkdir -p ~/sync/ai/claude/$name ~/sync/dotfiles/claude/$name
mv "$old"/memory ~/sync/dotfiles/claude/$name/
mv "$old"/* ~/sync/ai/claude/$name/          # transcripts and their dirs
rmdir "$old"                                  # the wrapper makes the links
```

Use separate sessions when working on multiple machines simultaneously.
Concurrent edits to `memory/MEMORY.md` can still create a Syncthing conflict.

`/memory-dream` (`~/.claude/skills/memory-dream`) consolidates the auto
memory by hand, the way the built-in auto-dream would. The built-in one
depends on a server-side feature flag, and Claude Code fetches no flags
while `DISABLE_TELEMETRY` is set (to any value, `0` included). The
skill reads what the user typed in the sessions since the last run
(through `jq`, without the tool output), finds
memories that have drifted from the code, and shows a numbered plan of
changes. It edits the memory only after the plan is approved. A run is
marked in `memory/.dream-last`, so that marker travels with the memory.

### JetBrains vmoptions

The IDE settings themselves stay out of this repo (JetBrains Backup and
Sync carries them), but VM options are not part of that sync, so the user
vmoptions file is written by chezmoi instead. The lines are listed
verbatim in the private toml:

```toml
[data.jetbrains]
options = ["-XX:MaxRAMPercentage=50"]   # every IDE on every machine

[data.jetbrains.per_product]      # key = config directory without the version
GoLand   = ["-Xmx8192m"]
DataGrip = ["-Xmx4096m"]

[data.jetbrains.per_host]         # the private toml is shared by syncthing, so
"<hostname>" = ["-Xmx4096m"]      # hardware sizes and machine-local paths
                                  # go by hostname
```

`run_after_jetbrains-vmoptions.sh` writes one marked block into the user
vmoptions file of the newest config directory of every IDE —
`~/.config/JetBrains/GoLand2026.2/goland64.vmoptions`, on macOS
`~/Library/Application Support/JetBrains/GoLand2026.2/goland.vmoptions`.
An IDE that is no longer installed is skipped (its launcher has to exist),
and older version directories are left as they are. Inside the block the
order is `options`, `per_product`, `per_host`; the JVM takes the last of
two conflicting values, so the more specific key wins.

The launcher concatenates that file with the one in the IDE's own `bin/`,
so the block carries the extra lines alone and the defaults stay — with
two exceptions it makes itself: `-XX:InitialRAMPercentage` here drops the
packaged `-Xms`, `-XX:(Max|Min)RAMPercentage` drops `-Xmx`, and any
`-XX:+...GC` drops the packaged GC flags. Options added by hand or through
`Help | Edit Custom VM Options` live outside the markers and are left
alone.

After an IDE upgrade, start the new version once (it creates the config
directory), then `chezmoi apply` and restart it — the vmoptions file is
per version, and the script writes to the newest directory only. Without
the table nothing is rendered at all.

### macOS window manager and bar

AeroSpace and SketchyBar use the same workspace numbers, application
assignments and bar modules as Sway and Waybar. The templates live under
`.config/aerospace/aerospace.toml` and `.config/sketchybar/`.

By default AeroSpace binds `ctrl` globally. Karabiner-Elements swaps Cmd and Ctrl
only on the external keyboard matched in `.config/karabiner/karabiner.json`.
The physical Cmd key then controls windows, and physical Ctrl sends Cmd
for app shortcuts. The built-in keyboard keeps the standard mapping.

Alacritty translates Cmd combinations back to terminal control characters
such as `^C`, `^R` and `^W`. Terminal copy and paste use Cmd+Shift+C/V,
physically Ctrl+Shift+C/V on a swapped keyboard. AeroSpace reserves
shortcuts like `ctrl-tab` and `ctrl-hjkl`. Use Cmd+Shift+[ or Cmd+Shift+]
for browser tabs. A Karabiner manipulator with an empty `to` can suppress
a conflicting system shortcut.

Install the following components once per machine.

```sh
brew tap FelixKratz/formulae
brew install sketchybar jq blueutil tesseract zbar macmon
brew tap ungive/media-control && brew install media-control   # now playing
brew install --cask nikitabobko/tap/aerospace sf-symbols font-sketchybar-app-font raycast
brew install --cask karabiner-elements    # pkg: run in a real terminal, asks sudo
make dotfiles.apply
brew services start sketchybar    # launchd, survives aerospace reloads
open -a AeroSpace                 # registers itself as a login item
```

Build the optional workspace swipe daemon from a compatible fork.
Replace `<user>` with the repository owner. Chezmoi provides the config.

```sh
git clone git@github.com:<user>/aerospace-swipe   # the fork
cd aerospace-swipe
git remote add upstream https://github.com/acsandmann/aerospace-swipe
make install                      # builds, ad-hoc signs, loads the launch agent
```

To update the fork, start with a clean working tree on your own branch
in the daemon checkout. Fetch and review the incoming changes.

```sh
git fetch upstream
git log --oneline HEAD..upstream/main
```

If the branch is private to you and you want to replay its commits on
`upstream/main`, run `git rebase upstream/main`. For a shared branch,
follow its merge policy. After successful integration, run `make install`
again and check the daemon's Accessibility permission.

Run that `open` from a plain terminal, never from a shell inside Claude
Code (or any tool that marks its children): `open` hands its environment
to the app and AeroSpace hands it to every terminal it spawns
(`inherit-env-vars`), so a `claude` started there sees
`CLAUDE_CODE_CHILD_SESSION` and stops saving transcripts ("Transcript
saving is off"). Relaunch with a clean environment when in doubt:

```sh
pkill -x AeroSpace
launchctl submit -l aerospace-relaunch -- /usr/bin/open -a AeroSpace
launchctl remove aerospace-relaunch
```

OCR (`ctrl-o`, `ocr-mac`) wants the Russian model next to the English
one in a dir that survives brew upgrades:

```sh
mkdir -p ~/.local/share/tessdata
curl -sfL -o ~/.local/share/tessdata/rus.traineddata \
    https://github.com/tesseract-ocr/tessdata_fast/raw/main/rus.traineddata
ln -sf /opt/homebrew/opt/tesseract/share/tessdata/eng.traineddata ~/.local/share/tessdata/
```

then in System Settings:

* Karabiner-Elements (`brew install --cask karabiner-elements`, a pkg,
  needs sudo in a real terminal): approve its driver extension and
  grant what its settings window asks for. Karabiner owns
  `karabiner.json` and rewrites it on every settings change, so the
  rules come from a chezmoi `modify_` script that merges them into
  whatever is there (no diff after a round trip, no `--force`). No
  Modifier Keys swap in macOS on top of it
* Privacy & Security → Accessibility: allow AeroSpace (it asks on first run)
* optional: Control Center → "Automatically hide and show the menu
  bar": Always (the bar carries the same information, the input source
  in the `keyboard` item; AeroSpace keeps the windows clear of the
  native menu bar either way)
* Desktop & Dock: "Automatically rearrange Spaces based on most recent
  use" off, "Displays have separate Spaces" on
* aerospace-swipe is sway's four-finger workspace swipe: a launchd
  daemon that reads `.config/aerospace-swipe/config.json` (chezmoi), so
  the settings are a file rather than a `defaults` domain. It needs
  Accessibility and prompts on first start. With `swipe_tolerance = 0`,
  only about one swipe in four registered during testing. The detector
  discarded the gesture whenever one finger moved less than `min_step`
  in a frame. The shipped value of 2 lets the fingers move at slightly
  different speeds. A rebuild changes the ad-hoc signature. If the
  permission stops working, verify the bundle ID, run
  `tccutil reset Accessibility com.example.swipe` for the matching build,
  run `make restart` in the daemon checkout and approve the prompt.
  After sleep the event tap can keep receiving events without touches
  ([upstream issue #14](https://github.com/acsandmann/aerospace-swipe/issues/14)).
  The fork exits after 500 consecutive such events so launchd can restart
  it. Check `/tmp/swipe.err` for restarts. The daemon also reconnected
  after an AeroSpace restart in testing. The previous SwipeAeroSpace app
  lost its socket connection on restart. The event tap is listen-only,
  so browsers may also interpret the gesture as back or forward. To
  prevent this, keep the system four-finger horizontal gesture **on**
  (`TrackpadFourFingerHorizSwipeGesture = 2` on both trackpads and
  `com.apple.trackpad.fourFingerHorizSwipeGesture` in globals, applied
  after a new login). Use one Space per display. macOS consumes the
  gesture while the daemon still sees the touches, and two-finger browser
  navigation continues to work. Full-screen apps add a Space and can
  interfere with this setup. Disable three-finger swipes for Mission
  Control and App Exposé and disable three-finger drag. In testing, drag
  captured the first touches of the four-finger swipe.
* Media keys stay with the bar's `media` item instead of opening Music:
  macOS routes them through `com.apple.rcd`, which launches the app on
  the first press. `Library/LaunchAgents/com.user.disable-rcd.plist`
  (chezmoi, macOS only) unloads that agent at login; it takes effect on
  the next login, or right away with
  `launchctl unload -w /System/Library/LaunchAgents/com.apple.rcd.plist`.
  A Bluetooth keyboard's Play/Pause bypasses rcd (bluetoothd hands it to
  MediaRemote itself, which launches Music when nothing plays), so the
  Karabiner script binds it on the ZMK keyboard to `media-control
  toggle-play-pause`, and only while `media-control get` sees a player.
  Bluetooth headphones can also send AVRCP commands directly. In one test,
  OnePlus Buds sent Play when placed in their charging case. To close
  unwanted Music launches, install noTunes from its cask, open it once
  and check its Login Item.
* Low Power Mode from the bar (`lowpower` toggle) needs `pmset` without
  a password, `sudo visudo -f /etc/sudoers.d/lowpower`:
  `<user> ALL=(root) NOPASSWD: /usr/bin/pmset -a lowpowermode 0, /usr/bin/pmset -a lowpowermode 1`;
  without it the click opens the Battery settings
* The Focus toggle in the bar (`focus`, waybar's notify/DND) works
  through the Focus menu bar item, which has to be shown always:
  `defaults -currentHost write com.apple.controlcenter FocusModes -int 18`
  and `killall ControlCenter` (Control Center → Focus → "Always Show in
  Menu Bar"). The bar clones that item's picture (the only readable
  state, its accessibility attributes never change), a click opens its
  popover and flips the Do Not Disturb checkbox, so
  sketchybar goes under Privacy & Security → Accessibility (without it
  the click opens the Focus settings) and under Full Disk Access for
  the bell's color and popup, which read the DoNotDisturb assertions
  store under ~/Library (re-grant after a brew upgrade moves the
  binary). In testing, importing a Shortcut required an iCloud login
  and the system DND hotkey ignored synthetic keystrokes.

Optional overrides in the private `chezmoi.toml`, all under
`[data.desktop]`:

```toml
aerospace_mod = "alt"                            # default "ctrl" (see above)
aerospace_monitor_odd  = ["1", "main"]           # workspaces 1, 3, 5, 7, 9
aerospace_monitor_even = ["2", "main"]           # workspaces 2, 6, 8, 10
```

The supported main modifiers are `ctrl` (default), `alt` and `cmd`.

**Check shortcut conflicts before selecting `cmd`.** AeroSpace binds
`Cmd+V`, `Cmd+S`, `Cmd+W`, `Cmd+F`, `Cmd+T`, `Cmd+N`, `Cmd+H` and `Cmd+Tab`
globally. These bindings can override paste, save, window switching and
other shortcuts. On keyboards where Karabiner swaps Cmd and Ctrl, the
same conflicts affect the physical Ctrl key.

With `alt`, use `alt-ctrl-p` to capture a window and `alt-ctrl-o` to
scan a QR code. With `cmd`, use `cmd-ctrl-p` to capture a monitor,
`cmd-ctrl-o` to record it and `cmd-ctrl-c` for clipboard history.
Add `shift` to the monitor shortcuts for annotation or recording with
audio. The default window and QR shortcuts remain `ctrl-alt-p` and
`ctrl-alt-o`.

Sway and AeroSpace both skip workspace 4 in the numbered shortcuts.
Run `aerospace list-monitors` to check names and positions. The one-based
index `2` selects the right Dell when two identical displays sit to the
left of the laptop. With a single external display on the left, `2` selects
the laptop instead.

To follow a monitor between docks, match its name or model. The default
odd-workspace list includes `sa300.*` because macOS can report a Samsung
display as `SA300/350/360` without the manufacturer.
[AeroSpace](https://nikitabobko.github.io/AeroSpace/guide) tries these
case-insensitive regular expressions in order and falls back to `main`.

```toml
aerospace_monitor_odd = ["dell.*", "samsung.*", "sa300.*", "main"]
```

The bar runs the same module scripts as waybar (`weather`,
`gitlab-status`, `jira-status`; the traffic and car modules stay on
Linux): they
print waybar JSON and `sketchybar/plugins/waybar.sh` paints it, text as
the label, class as the color from `waybar/style.css`, tooltip as a popup
under the mouse. The scripts stay portable through two helpers in
`~/.local/bin`: `open-url` (xdg-open / open) and `menu-pick` (fuzzel /
an AppleScript list dialog) for the pick menus. Each module hides itself
without its setup, so on the Mac gitlab needs `glab auth login` and jira
the `jira-cli` config and the PAT in the work pass store. Bluetooth comes from `blueutil` (brew), what is
playing from `media-control` (the mediaremote-adapter; sketchybar's own
`media_change` event is dead on macOS 15.4+ where Apple locked
  MediaRemote down), polled every 5 s. A click toggles play/pause. Use
  the native menu bar to interact with tray items. SketchyBar's clones
  of these items are images. Syncthing has a module of its own
(`syncthing-status`, both bars): hidden while every folder is idle and
every device is connected and caught up, otherwise it counts what is
left to pull, the devices that are away (`⊘`) and the folders in error,
with the breakdown in the tooltip; the same script prints a table for
the terminal (`syncthing-status show`) and opens the web GUI on click,
and it reads the address and the API key from syncthing's own
`config.xml`. The wired link, the toggles (keep-awake via `caffeinate`,
Low Power Mode, Focus), the power menu, the recording indicator, the system health
(`system-stats-mac`: temperature on the bar, cpu/load/mem in the popup,
sensors read by macmon without root) and the calendar / battery-time /
Wi-Fi-signal popups are small plugins of their own.

The sway session extras have macOS scripts of their own, all under
`~/.local/bin` and bound in `aerospace.toml` (notifications through
`notify-mac`, terminal-notifier in place of notify-send): `screenshot-mac` (area,
clipboard, window, monitor; files land in `XDG_SCREENSHOTS_DIR`, the
same path as on Linux), `ocr-mac`, `qr-mac`, `aerospace-bindings` (the
cheatsheet, fzf in a floating terminal), `notify-send` (the libnotify
command line over notify-mac, so hooks and shared scripts that call it
— repo-tools' — notify here too), `screen-record-mac` (one key
starts and stops; the focused window's frame or the monitor, since
screencapture has no interactive video area; `--audio` records what the
apps play plus the mic — macOS has no such source, so `audio-device`,
a small CoreAudio CLI in Swift built by the darwin-audio-device script,
creates a "Recording" aggregate and a "Recording Out" multi-output
over BlackHole (`brew install --cask blackhole-2ch`, then
`sudo killall coreaudiod` once) and flips the system output for the
duration), `scratch-term-mac` (the
drop-down terminal, parked on the hidden workspace S and centered with
System Events on every show), `display-kick` (`d` in the service mode:
an external display that stays black after sleep although macOS lists it
as online gets its mode set again, another refresh rate for two seconds
and back) and `autostart-mac` (after-startup-command:
a random wallpaper when the wallpaper dir exists on the machine, the
  `dev` zellij and `cli` terminals on workspaces 2 and 1). Add other
  applications to Login Items for automatic placement by window rules.
  The launcher (`ctrl-d`) uses Raycast. Resolve any conflicts under
  Keyboard → Keyboard Shortcuts → Spotlight. The lock action
  (`ctrl-esc`) sends the system Lock Screen shortcut via System Events.
  The tested Sequoia installation had no `CGSession`.

Disabling Spotlight indexing is optional. The original workstation used
`sudo mdutil -a -i off && sudo mdutil -a -E` to disable indexing and erase
existing indexes on all volumes. Skip this step if you use Spotlight
search or only need to change the shortcuts.

AeroSpace lacks Sway's focus-parent and modifier-drag tiling actions.
macOS handles media and brightness keys. The Linux mail, USB storage and
battery charge limit integrations are platform-specific.

## Fish functions and abbreviations

Autoloaded from `fish/functions/`; deps in parentheses are installed by
hand (see the pacman/AUR notes).

| Command | Does |
|---|---|
| `extract FILE` | unpack any archive by extension |
| `mkcd DIR` | `mkdir -p` && `cd` |
| `tarzst DIR` | pack a directory into `DIR.tar.zst` |
| `rarr DIR` | rar with 10% recovery record (AUR `rar`) |
| `parr DIR` | single par2 set (10%) over a directory — immutable exports leaving btrfs; repair with `par2 repair DIR.par2` (`par2cmdline`) |
| `parr-each DIR` | per-file par2 sets, incremental, reports orphans — for directories that keep changing |
| `parr-verify DIR` / `parr-repair DIR` | check / fix the per-file sets |
| `rhashr DIR` | `DIR.sha256` integrity audit, incremental via `rhash --update` (`rhash`) |
| `rhash-verify DIR` | verify against `DIR.sha256`, lists missing files |
| `zl-layout NAME` | attach-or-create a zellij session |
| `showfiles` / `hidefiles` | macOS Finder hidden-files toggle |

Abbreviations (`config.fish`):

| Abbr | Expands to | OS |
|---|---|---|
| `vim` | `nvim` | all |
| `kk` | `kubectl` | all |
| `ls` | `eza --icons --group-directories-first` | all |
| `news` | `yay -Pwwq` (Arch news) | linux |
| `mirrors-update` | `reflector … --save /etc/pacman.d/mirrorlist` | linux |
| `poweroff` / `reboot` | graceful `power` wrapper (closes windows first) | linux |
| `ql` | `qlmanage -p` (Quick Look) | macOS |
| `cpwd` | `pwd \| pbcopy` | macOS |
| `flushdns` | flush DNS cache + HUP mDNSResponder | macOS |
| `ports` | `lsof -iTCP -sTCP:LISTEN -n -P` | macOS |

### Local AUR packages

On Arch Linux, the [`aur` function](home/private_dot_config/private_fish/functions/aur.fish)
looks for a package directory in `aur` first, then `aur-pub`. By default both
sit beside this checkout. Set `aur_repo_parent` under `[data.personal]` to
choose another parent directory. Tab completes package names from both.

Use a clean checkout. The helper runs `yay -Bi`, which can reset tracked
files before building. The short form
`aur tokyonight-gtk-theme-storm-git` does the same as the full command.

```fish
aur -S tokyonight-gtk-theme-storm-git
```

The makepkg settings for these two trees put sources, build trees and
packages under `$XDG_CACHE_HOME/makepkg` (default `~/.cache/makepkg`).
`yay -Sc` leaves this cache untouched. Run `aur -Sc` to review the cleanup
list and sizes for **both** trees before confirming. The helper keeps VCS
clones named in the available `.SRCINFO` files. Update those files first
if the package sources have changed.

## Notes

* fish functions live in `functions/` (autoloaded); macOS-only ones are
  excluded on other systems via `home/.chezmoiignore`.
* gpg: pinentry is picked per OS in `gpg-agent.conf.tmpl` (pinentry-mac on
  macOS, `/usr/bin/pinentry` elsewhere).
* `dotfiles.merge*` needs a merge tool: chezmoi defaults to `vimdiff`, which
  neovim does not provide, so the private chezmoi.toml names one. A custom
  command gets no default arguments, hence the explicit three files —
  destination (what is in `$HOME`), source (the file in the repo), target
  (what chezmoi would render). Edit the source one.

  ```toml
  [merge]
  command = "nvim"
  args = ["-d", "{{ .Destination }}", "{{ .Source }}", "{{ .Target }}"]
  ```
* limine: the deploy edits `/etc/default/limine` and `/boot/limine.conf` but
  does not regenerate boot entries — kernel cmdline changes take effect on the
  next kernel transaction (or run `limine-update` by hand).
