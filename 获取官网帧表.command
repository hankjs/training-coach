#!/bin/sh
set -eu
cd "$(dirname "$0")"
if [ "$#" -ne 1 ]; then
    echo "用法：./获取官网帧表.command 存档目录（同目录续传，游戏更新后指定新目录）" >&2
    exit 2
fi
cache="${XDG_CACHE_HOME:-$HOME/.cache}/training-coach/playwright-1.66.1"
if [ ! -f "$cache/node_modules/playwright-core/package.json" ]; then
    npm install --prefix "$cache" --no-audit --no-fund --ignore-scripts playwright-core@1.66.1
fi
NODE_PATH="$cache/node_modules" node tools/fetch_official_frames.cjs "$1"
exec python3 tools/official_frames.py "$1" --out "$1/derived" --require-complete
