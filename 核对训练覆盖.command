#!/bin/sh
set -eu
cd "$(dirname "$0")"
if [ "$#" -ne 3 ]; then
    echo "用法：./核对训练覆盖.command 官网存档目录 构建证据目录 新报告目录" >&2
    exit 2
fi
official="$1/derived/official-frames.json"
evidence="${2%/}"
report="$3"
[ -d "$evidence/qa" ] && [ -f "$official" ] || { echo '请检查官网和证据目录' >&2; exit 2; }
build="${evidence##*/}"
case "$build" in *[!0-9]*|'') echo '证据目录应以 Steam 构建号命名' >&2; exit 2;; esac
mkdir "$report"
python3 -m tools.training_coverage "$official" --qa "$evidence/qa" --build "steam-build:$build" --out "$report/coverage"
if [ -d "$evidence/ranked" ]; then
    python3 -m tools.ranked_training_needs "$evidence/ranked" --out "$report/ranked"
else
    echo '未提供排位样本，仅检查训练采集' >&2
fi
set --
for folder in training-batch training-routes; do
    db="$evidence/qa/$folder/training.sqlite3"
    if [ -s "$db" ]; then set -- "$@" "$db"; fi
done
if [ "$#" -gt 0 ]; then
    python3 -m tools.training_observations "$official" "$@" --build "steam-build:$build" --coverage "$report/coverage/coverage.json" --out "$report/observations.csv"
else
    echo '未发现已导出的训练数据库，跳过实测汇总' >&2
fi
