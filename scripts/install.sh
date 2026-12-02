#!/bin/bash
# 一键安装：检查环境、装依赖、生成配置、跑自检
set -euo pipefail

ROOT="$(cd "$(dirname "$0")/.." && pwd)"
cd "$ROOT"

bold() { printf "\033[1m%s\033[0m\n" "$1"; }
ok()   { printf "  \033[32mOK\033[0m %s\n" "$1"; }
bad()  { printf "  \033[31mFAIL\033[0m %s\n" "$1"; }
warn() { printf "  \033[33m!\033[0m %s\n" "$1"; }

bold "1/4 检查 Python"
PY=""
for cand in python3.13 python3.12 python3.11 python3.10 python3; do
  if command -v "$cand" >/dev/null 2>&1; then
    v="$("$cand" -c 'import sys;print("%d.%d"%sys.version_info[:2])' 2>/dev/null || echo 0.0)"
    major="${v%%.*}"; minor="${v##*.}"
    if [ "$major" -eq 3 ] && [ "$minor" -ge 10 ]; then PY="$cand"; break; fi
  fi
done
if [ -z "$PY" ]; then
  bad "需要 Python 3.10 以上"
  echo "  macOS 建议：brew install python@3.12"
  exit 1
fi
ok "使用 $PY"

bold "2/4 安装依赖"
if ! "$PY" -c "import lark_oapi" >/dev/null 2>&1; then
  "$PY" -m pip install --quiet -r requirements.txt && ok "已安装 lark-oapi" || { bad "安装失败"; exit 1; }
else
  ok "lark-oapi 已存在"
fi

bold "3/4 准备配置"
if [ ! -f config/config.json ]; then
  cp config/config.example.json config/config.json
  chmod 600 config/config.json
  warn "已生成 config/config.json，请填入飞书 App ID / Secret"
else
  ok "config/config.json 已存在"
fi

bold "4/4 自检"
"$PY" -m bridge.doctor || true

echo
bold "接下来"
echo "  1. 缺凭证就编辑 config/config.json"
echo "  2. 前台试跑：$PY -m bridge"
echo "  3. 后台常驻：bash scripts/service.sh install"
