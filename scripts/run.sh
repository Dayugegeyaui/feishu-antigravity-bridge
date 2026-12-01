#!/bin/bash
# 前台启动（调试用）
cd "$(dirname "$0")/.."
exec python3 -m bridge.main
