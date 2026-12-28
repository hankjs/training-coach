#!/bin/sh
set -eu

expected=studio.hank.sf6
name=$(plutil -extract productName raw src-tauri/tauri.conf.json)
app="src-tauri/target/release/bundle/macos/$name.app"

check_id() {
    id=$(plutil -extract CFBundleIdentifier raw "$1/Contents/Info.plist")
    if [ "$id" != "$expected" ]; then
        echo "$1 的 Bundle ID 应为 ${expected}，实际为 $id" >&2
        exit 1
    fi
}

verify() {
    check_id "$1"
    codesign --verify --strict -R="identifier \"$expected\"" "$1"
}

case "$1" in
    check) verify "$app"; echo "Bundle ID $expected"; exit 0 ;;
    install) ;;
    *) exit 2 ;;
esac

dest="/Applications/$name.app"
if [ -L "$dest" ]; then
    echo "安装位置是符号链接，已停止安装 $dest" >&2
    exit 1
fi
if [ -e "$dest" ]; then
    check_id "$dest"
fi

# Stage on the destination volume so an interrupted copy leaves the old app intact.
stage=$(mktemp -d /Applications/.sf6-install.XXXXXXXX)
cleanup() {
    if [ -d "$stage/previous.app" ] && [ ! -e "$dest" ]; then
        mv "$stage/previous.app" "$dest" || return 1
    fi
    rm -rf "$stage"
}
trap cleanup EXIT
trap 'exit 1' HUP INT TERM
ditto "$app" "$stage/$name.app"
verify "$stage/$name.app"
if [ -e "$dest" ]; then
    mv "$dest" "$stage/previous.app"
fi
mv "$stage/$name.app" "$dest"
echo "已安装 $dest"
