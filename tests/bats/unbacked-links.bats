#!/usr/bin/env bats

# Use real copies and links under a throwaway home. Simulate rsync so a
# failure can be injected at either verification.
setup() {
    export HOME="$BATS_TEST_TMPDIR/home"
    export XDG_STATE_HOME="$HOME/state" PATH="$HOME/bin:$PATH"
    mkdir -p "$HOME/bin" "$HOME/.unbacked" "$HOME/cache"
    printf 'original\n' > "$HOME/cache/data"
    script="$BATS_TEST_DIRNAME/../../install/unbacked-links.sh"

    cat > "$HOME/bin/rsync" <<'SH'
#!/bin/sh
case "$5" in
    "$HOME/.unbacked/.moved/"*) stage=backup ;;
    "$HOME/.unbacked/cache/") stage=destination ;;
    *) exit 99 ;;
esac
echo "$stage" >> "$HOME/checks"
if [ "$stage" = backup ] && [ "$CONFLICT" = 1 ]; then
    printf 'concurrent\n' > "$HOME/.unbacked/cache"
fi
if [ "$stage" = "$FAIL_AT" ]; then
    echo "comparison failed" >&2
    exit "$FAIL_CODE"
fi
if [ "$DIFFERENT" = "$stage" ]; then
    echo '>f..t...... data'
fi
SH
    chmod +x "$HOME/bin/rsync"
    export FAIL_AT='' FAIL_CODE=0 DIFFERENT='' CONFLICT=0
}

assert_untouched() {
    [ "$status" -eq 1 ]
    [ -d "$HOME/cache" ]
    [ ! -L "$HOME/cache" ]
    [ "$(cat "$HOME/cache/data")" = original ]
    [ ! -e "$XDG_STATE_HOME/unbacked/layout" ]
}

@test "failed backup comparison stops before the move even with empty stdout" {
    export FAIL_AT=backup FAIL_CODE=23
    run bash "$script" --add cache
    assert_untouched
    [ "$(cat "$HOME/checks")" = backup ]
    [ ! -e "$HOME/.unbacked/cache" ]
}

@test "failed destination comparison preserves the source despite empty stdout" {
    export FAIL_AT=destination FAIL_CODE=12
    run bash "$script" --add cache
    assert_untouched
    [ "$(cat "$HOME/checks")" = $'backup\ndestination' ]
}

@test "rsync reporting differences with status zero prevents linking" {
    export DIFFERENT=destination
    run bash "$script" --add cache
    assert_untouched
    [ "$(cat "$HOME/checks")" = $'backup\ndestination' ]
}

@test "two clean comparisons allow the move and record the link" {
    run bash "$script" --add cache
    [ "$status" -eq 0 ]
    [ "$(cat "$HOME/checks")" = $'backup\ndestination' ]
    [ "$(readlink "$HOME/cache")" = "$HOME/.unbacked/cache" ]
    [ "$(cat "$HOME/cache/data")" = original ]
    [ "$(cat "$XDG_STATE_HOME/unbacked/layout")" = $'link\tcache\tcache' ]
}

@test "an existing file is never overwritten by another file" {
    printf 'preserve\n' > "$HOME/.unbacked/data"
    run bash "$script" --add cache/data data
    assert_untouched
    [ ! -L "$HOME/cache/data" ]
    [ "$(cat "$HOME/.unbacked/data")" = preserve ]
    [ ! -e "$HOME/.unbacked/.moved" ]
}

@test "a destination symlink cannot redirect a file copy" {
    printf 'preserve\n' > "$HOME/other"
    ln -s "$HOME/other" "$HOME/.unbacked/data"
    run bash "$script" --add cache/data data
    assert_untouched
    [ ! -L "$HOME/cache/data" ]
    [ "$(readlink "$HOME/.unbacked/data")" = "$HOME/other" ]
    [ "$(cat "$HOME/other")" = preserve ]
    [ ! -e "$HOME/.unbacked/.moved" ]
}

@test "a dangling destination symlink is rejected before the backup" {
    ln -s "$HOME/missing" "$HOME/.unbacked/cache"
    run bash "$script" --add cache
    assert_untouched
    [ "$(readlink "$HOME/.unbacked/cache")" = "$HOME/missing" ]
    [ ! -e "$HOME/missing" ]
    [ ! -e "$HOME/.unbacked/.moved" ]
}

@test "restoring a missing link can reuse a store on another disk" {
    mkdir -p "$HOME/install/export" "$HOME/store"
    cp "$script" "$HOME/install/unbacked-links.sh"
    printf '.cache/tool\tcache\n' > "$HOME/install/export/unbacked-links.map"
    ln -s "$HOME/store" "$HOME/.unbacked/cache"
    run bash "$HOME/install/unbacked-links.sh" --apply
    [ "$status" -eq 0 ]
    [ "$(readlink "$HOME/.cache/tool")" = "$HOME/.unbacked/cache" ]
    [ "$(readlink "$HOME/.unbacked/cache")" = "$HOME/store" ]
    [ ! -e "$HOME/checks" ]
    run bash "$script" --scan
    [ "$status" -eq 0 ]
    [ "$output" = $'.cache/tool\tcache' ]
    run bash "$script" --check
    [ "$status" -eq 0 ]
}

@test "a symlink in a parent cannot redirect the move or the backup" {
    mkdir "$HOME/store"
    ln -s "$HOME/store" "$HOME/.unbacked/nested"
    run bash "$script" --add cache nested/cache
    assert_untouched
    [ ! -e "$HOME/.unbacked/.moved" ]
    [ ! -e "$HOME/store/cache" ]
    ln -s "$HOME/store" "$HOME/.unbacked/.moved"
    run bash "$script" --add cache
    assert_untouched
    [ ! -e "$HOME/checks" ]
    [ -z "$(find "$HOME/store" -mindepth 1 -print -quit)" ]
}

@test "a failed record write is visible and registration can be retried" {
    touch "$XDG_STATE_HOME"
    run bash "$script" --add cache
    [ "$status" -eq 1 ]
    [[ "$output" != *"added;"* ]]
    [ "$(cat "$HOME/cache/data")" = original ]
    mv "$XDG_STATE_HOME" "$HOME/obstacle"
    run bash "$script" --add cache
    [ "$status" -eq 0 ]
    [ "$(cat "$XDG_STATE_HOME/unbacked/layout")" = $'link\tcache\tcache' ]
}

@test "a read error cannot replace the previous layout with one record" {
    mkdir -p "$XDG_STATE_HOME/unbacked"
    printf 'link\tother\tother\n' > "$XDG_STATE_HOME/unbacked/layout"
    printf '#!/bin/sh\nexit 1\n' > "$HOME/bin/awk"
    chmod +x "$HOME/bin/awk"
    run bash "$script" --add missing
    [ "$status" -eq 1 ]
    [ "$(cat "$XDG_STATE_HOME/unbacked/layout")" = $'link\tother\tother' ]
}

@test "an existing source cannot be moved through a directory symlink" {
    mkdir "$HOME/store"
    ln -s "$HOME/store" "$HOME/.unbacked/cache"
    run bash "$script" --add cache
    assert_untouched
    [ ! -e "$HOME/store/data" ]
    [ ! -e "$HOME/checks" ]
}

@test "a nonempty directory is not merged or replaced" {
    mkdir "$HOME/.unbacked/cache"
    printf 'preserve\n' > "$HOME/.unbacked/cache/.hidden"
    run bash "$script" --add cache
    assert_untouched
    [ "$(cat "$HOME/.unbacked/cache/.hidden")" = preserve ]
    [ ! -e "$HOME/.unbacked/cache/data" ]
    [ ! -e "$HOME/.unbacked/.moved" ]
}

@test "a failed directory inspection cannot be mistaken for an empty directory" {
    mkdir "$HOME/.unbacked/cache"
    printf '#!/bin/sh\nexit 1\n' > "$HOME/bin/find"
    chmod +x "$HOME/bin/find"
    run bash "$script" --add cache
    assert_untouched
    [ -d "$HOME/.unbacked/cache" ]
    [ ! -e "$HOME/.unbacked/.moved" ]
}

@test "an empty directory can be replaced" {
    mkdir "$HOME/.unbacked/cache"
    run bash "$script" --add cache
    [ "$status" -eq 0 ]
    [ "$(readlink "$HOME/cache")" = "$HOME/.unbacked/cache" ]
    [ "$(cat "$HOME/.unbacked/cache/data")" = original ]
}

@test "a destination created during backup survives" {
    export CONFLICT=1
    run bash "$script" --add cache
    assert_untouched
    [ "$(cat "$HOME/checks")" = backup ]
    [ "$(cat "$HOME/.unbacked/cache")" = concurrent ]
}
