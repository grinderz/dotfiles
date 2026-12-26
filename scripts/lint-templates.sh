#!/usr/bin/env bash
# Keep chezmoi away from the user's settings, password store and state.
set -euo pipefail

cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.."
tmp=$(mktemp -d)
trap 'rm -rf "$tmp"' EXIT

render() {
    env -i HOME="$tmp" PATH="$PATH" chezmoi --config /dev/null --config-format toml \
        --source "$PWD/home" --destination "$tmp" --persistent-state "$tmp/state.db" \
        --override-data "$2" execute-template --file "$1"
}

case "$1" in
    sketchybar)
        # Match the plugins' source=../env.sh directives without installing the bar.
        bar=home/private_dot_config/sketchybar
        mkdir "$tmp/plugins"
        render "$bar/env.sh.tmpl" '{"chezmoi":{"os":"darwin"}}' > "$tmp/env.sh"
        shellcheck -x --source-path="$tmp/plugins" "$tmp/env.sh" "$bar"/plugins/*.sh
        ;;
    fish)
        # Fish reads only the first script argument. Check each file separately.
        dir=home/private_dot_config/private_fish
        find "$dir" -type f -name '*.fish' -print0 | while IFS= read -r -d '' file; do
            fish --no-config --no-execute "$file"
        done
        for platform in linux darwin; do
            data='{"chezmoi":{"os":"'"$platform"'"}, "work":{
                "jira_pass":"test/jira", "okd_url":"https://example.org",
                "okd_user":"example", "okd_api_url":"https://api.example.org",
                "okd_pass_path":"test/okd"}}'
            find "$dir" -type f -name '*.fish.tmpl' -print0 | while IFS= read -r -d '' file; do
                output="$tmp/$platform-${file##*/}"
                render "$file" "$data" > "$output"
                fish --no-config --no-execute "$output"
            done
        done
        ;;
    *) echo "usage: $0 sketchybar|fish" >&2; exit 1 ;;
esac
