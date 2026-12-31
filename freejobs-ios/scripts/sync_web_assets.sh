#!/usr/bin/env bash
# 웹 앱(tax/index.html)을 iOS 앱 번들 폴더로 복사한다.
# 웹 화면을 고친 뒤 이 스크립트를 한 번 돌리면 iOS 앱에도 같은 화면이 들어간다.
#
# 사용법:
#   ./scripts/sync_web_assets.sh                 # ../tax 또는 ../gh-youngjun101/tax 를 자동으로 찾음
#   ./scripts/sync_web_assets.sh /경로/tax        # 직접 지정
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
DEST="$ROOT/FreeJobs/Resources/Web"
FILES=(index.html supabase-config.js jobs.json privacy.html delete-account.html manifest.webmanifest icon-192.png icon-512.png apple-touch-icon.png)

SRC=""
for candidate in "${1:-}" "$ROOT/../tax" "$ROOT/../gh-youngjun101/tax"; do
  if [ -n "$candidate" ] && [ -f "$candidate/index.html" ]; then
    SRC="$candidate"
    break
  fi
done

if [ -z "$SRC" ]; then
  echo "웹 앱 폴더(tax/index.html)를 찾지 못했습니다. 경로를 인자로 넘겨 주세요." >&2
  exit 1
fi

mkdir -p "$DEST"
for name in "${FILES[@]}"; do
  if [ -f "$SRC/$name" ]; then
    cp "$SRC/$name" "$DEST/$name"
    echo "복사: $name"
  else
    echo "건너뜀(없음): $name"
  fi
done

echo "웹 자산 동기화 완료 → $DEST"
