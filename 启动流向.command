#!/bin/zsh
cd -- "${0:A:h}"
if command -v python3 >/dev/null 2>&1; then
  python3 launcher.py
else
  echo '需要 Python 3.9 或更新版本。'
fi
