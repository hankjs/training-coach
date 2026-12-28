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

# Tauri embeds the Vite entry filename in the executable. Check it before
# replacing an installation, even when the version and bundle ID are unchanged.
check_frontend() {
    entry=$(sed -n 's|.*src="/assets/\(index-[a-zA-Z0-9_-]*\.js\)".*|\1|p' desktop-dist/index.html)
    executable=$(plutil -extract CFBundleExecutable raw "$1/Contents/Info.plist")
    if [ -z "$entry" ] || [ ! -f "desktop-dist/assets/$entry" ] ||
        ! LC_ALL=C grep -aFq "$entry" "$1/Contents/MacOS/$executable"; then
        echo "安装包与本次构建的前端不一致，已停止安装" >&2
        exit 1
    fi
    echo "前端版本 $entry"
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
check_frontend "$stage/$name.app"
if [ -e "$dest" ]; then
    mv "$dest" "$stage/previous.app"
fi
mv "$stage/$name.app" "$dest"
echo "已安装 $dest"
if pgrep -x "$executable" >/dev/null; then
    echo "检测到运行中的 ${name}，请按 ⌘Q 完全退出，再从 $dest 启动新版。"
fi
