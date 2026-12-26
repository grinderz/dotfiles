SHELL := /usr/bin/env bash -o errtrace -o pipefail -o noclobber -o errexit -o nounset

CHEZMOI_SRC := $(CURDIR)/home

# every target here is a command, not a file
.PHONY: lint.shellcheck lint.fish lint.ruff lint.pre-commit lint test test.bats \
	install.export install.validate install.export.mac install.validate.mac FORCE


##@ General


.DEFAULT_GOAL := help
.PHONY: help
help: ## Display this help screen
	@awk 'BEGIN {FS = ":.*##"; printf "\nUsage:\n  make \033[36m<target>\033[0m\n"} \
		/^[a-zA-Z_0-9.\/%-]+:.*?##/ { printf "  \033[36m%-20s\033[0m %s\n", $$1, $$2 } \
		/^##@/ { printf "\n\033[1m%s\033[0m\n", substr($$0, 5) } ' $(MAKEFILE_LIST)


##@ Lint


# Check shell scripts by shebang, excluding templates and the msmtpq
# scripts vendored from msmtp. SketchyBar needs its rendered environment.

lint.shellcheck: ## Check shell scripts with ShellCheck
	find home/dot_local/bin install scripts -type f ! -name '*.tmpl' \
		! -name 'executable_msmtpq' ! -name 'executable_msmtp-queue' \
		-exec grep -lE '^#!/(usr/)?bin/(env )?(sh|bash)' {} + | xargs shellcheck
	shellcheck tests/bats/*.bats
	scripts/lint-templates.sh sketchybar

lint.fish: ## Check Fish syntax, including rendered Linux and macOS templates
	scripts/lint-templates.sh fish

RUFF_VERSION ?= 0.17.8

lint.ruff: ## Check Python files and scripts with Ruff
	scripts/lint-python.sh $(RUFF_VERSION)

PRE_COMMIT_VERSION ?= 4.7

lint.pre-commit: ## Run pre-commit hooks on all tracked files
	uvx pre-commit@$(PRE_COMMIT_VERSION) run --all-files $(args)

lint: lint.shellcheck lint.fish lint.ruff lint.pre-commit ## Run all linters


##@ Tests


test.bats: ## Exercise the unbacked move and verification steps in a temporary home
	bats tests/bats

.PHONY: check.python
check.python:
	@python3 -I -c 'import sys; sys.version_info >= (3, 14) or sys.exit("Python 3.14+ is required on the workstation")'

test: test.bats | check.python ## Run offline Bats and Python tests
	python3 -m unittest discover -s tests -p 'test_*.py'


##@ Reproducible installation


# refresh the reference exports from the live system; subvolumes.map and
# mkinitcpio.conf.template stay hand-maintained (see install/README.md)

install.export: ## Refresh the Arch Linux installation exports
	@test "$$(uname -s)" = Linux || { echo "error: linux-only target" >&2; exit 1; }
	pacman -Qqen >| install/export/packages-native.txt
	pacman -Qqem >| install/export/packages-foreign.txt
	systemctl list-unit-files --state=enabled --no-legend | awk '{print $$1}' >| install/export/enabled-units.txt
	@# services the boot itself pulls in: running and in the dependency tree
	@# of default.target. One that is up only because of a manual start, a
	@# socket, D-Bus or a device (docker, pcscd, upower, bluetooth...) comes
	@# and goes between exports, so it stays out. validate.sh filters alike.
	{ systemctl list-dependencies --all --plain --no-legend default.target | awk '{print "boot", $$1}'; \
		systemctl list-units --type=service --state=running --no-legend --plain | awk '{print "up", $$1}'; } \
		| awk '$$1 == "boot" { boot[$$2] = 1; next } boot[$$2] { print $$2 }' \
		| sort >| install/export/running-services.txt
	systemctl list-units --type=timer --state=active --no-legend --plain | awk '{print $$1}' | sort >| install/export/timers.txt
	flatpak list --app --columns=application >| install/export/flatpaks.txt
	@# per-app permission overrides: the files themselves, user scope then
	@# system scope, each under a "# <scope> <app>" header
	{ for f in $$HOME/.local/share/flatpak/overrides/*; do \
		[ -f "$$f" ] || continue; \
		printf '# user %s\n' "$${f##*/}"; cat "$$f"; echo; \
	done; for f in /var/lib/flatpak/overrides/*; do \
		[ -f "$$f" ] || continue; \
		printf '# system %s\n' "$${f##*/}"; cat "$$f"; echo; \
	done; } >| install/export/flatpak-overrides.txt
	cd install/export && while IFS="$$(printf '\t')" read -r _ mp _; do \
		rmp=$${mp//@USER@/$$USER}; \
		printf '%s\t%s\n' "$$(stat -c '%U:%G %a' "$$rmp" 2>/dev/null || echo missing)" "$$mp"; \
	done < subvolumes.map | sed "s/\b$$USER\b/@USER@/g" >| subvolume-perms.txt
	bash install/unbacked-links.sh --scan >| install/export/unbacked-links.map
	git diff --stat -- install/export

install.validate: ## Compare the Arch Linux system with the exports
	bash install/validate.sh

# the mac has no disks to prepare, only what sits on top of macOS: the
# exports are its Brewfile and friends, made and checked on the mac itself
install.export.mac: ## Refresh the macOS installation exports
	@test "$$(uname -s)" = Darwin || { echo "error: mac-only target" >&2; exit 1; }
	bash install/mac-export.sh
	git diff --stat -- install/export/mac

install.validate.mac: ## Compare the macOS system with the exports
	bash install/mac-validate.sh


##@ Dotfiles (chezmoi)


CHEZMOI := chezmoi --source $(CHEZMOI_SRC)

# any chezmoi verb that takes no path: make dotfiles.diff, dotfiles.status,
# dotfiles.apply, dotfiles.merge-all, dotfiles.verify ...; extra flags go
# through args ("make dotfiles.apply args=--dry-run"). FORCE stands in for
# .PHONY, which does not reach pattern rules.
dotfiles.%: FORCE ## Run a chezmoi command (status, diff, apply, merge-all)
	$(CHEZMOI) $* $(args)

# usage: make dotfiles.add/.config/fish/config.fish  (path relative to $HOME)
dotfiles.add/%: FORCE ## Add a file by path relative to $HOME
	$(CHEZMOI) add $(HOME)/$* $(args)

# three-way merge for a file edited in place: source, target and the last
# applied state go into $EDITOR (vimdiff by default), so a hand-tweaked
# config comes back into the repo without losing template markup; the
# same for every file that differs is dotfiles.merge-all above
# usage: make dotfiles.merge/.config/fish/config.fish  (path relative to $HOME)
dotfiles.merge/%: FORCE ## Merge local changes to a file relative to $HOME
	$(CHEZMOI) merge $(HOME)/$* $(args)

FORCE:


##@ System configuration (pyinfra, % = host or group)


# usage: make infra.linux.<host> deploy=pacman args="--dry"
#
# paramiko cannot read ed25519-sk key files and gpg-agent refuses to host
# them, so each run gets a throwaway OpenSSH agent with the sk key loaded
# (pyinfra >= 3.10 / PR 1858 makes agent-held sk keys work). The key is
# this machine's personal one, personal_key / personal_key_by_host of the
# private toml through .chezmoitemplates/personal-key, the same as the
# IdentityFile in .ssh/config; override on the command line if needed
PYINFRA_SSH_KEY ?= $(shell $(CHEZMOI) execute-template '{{ template "personal-key" . }}')

infra.linux.%: ## Run deploy=NAME over SSH on Linux (args=--dry)
	cd infra && ssh-agent bash -c 'ssh-add -q $(PYINFRA_SSH_KEY) && pyinfra --diff --limit $* linux.py deploys/$(deploy).py $(args)'

# --- infra, local machine only (no ssh, no agent) ---
# usage: make infra.local.linux.local deploy=pacman args="--dry"
# guarded by uname: local linux deploys must not run on a macos machine

infra.local.linux.%: ## Run deploy=NAME locally on Linux (args=--dry)
	@test "$$(uname -s)" = Linux || { echo "error: linux-only target, this machine is $$(uname -s)" >&2; exit 1; }
	@# one sudo auth (yubikey touch / password) per run: prime the normal
	@# tty-scoped timestamp; pyinfra gets no password and its sudo -n
	@# rides the cache (its children share this terminal's ctty)
	sudo -v
	cd infra && pyinfra --diff --limit $* linux.py deploys/$(deploy).py $(args)

# usage: make infra.local.macos.local deploy=openconnect args="--dry"

infra.local.macos.%: ## Run deploy=NAME locally on macOS (args=--dry)
	@test "$$(uname -s)" = Darwin || { echo "error: macos-only target, this machine is $$(uname -s)" >&2; exit 1; }
	cd infra && pyinfra --diff --limit $* macos.py deploys/$(deploy).py $(args)
