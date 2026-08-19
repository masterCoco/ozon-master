#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")"

echo "=== Ozon Master Git Push ==="
if ! git rev-parse --is-inside-work-tree >/dev/null 2>&1; then
  echo "[ERROR] This folder is not a git repository."
  exit 1
fi

if ! git remote get-url origin >/dev/null 2>&1; then
  read -r -p "Enter GitHub repo URL (e.g. https://github.com/masterCoco/ozon-master.git): " REPO_URL
  if [ -z "${REPO_URL:-}" ]; then
    echo "[ERROR] No repo URL provided."
    exit 1
  fi
  git remote add origin "$REPO_URL"
  echo "[OK] remote origin added."
else
  echo "[OK] remote origin already exists:"
  git remote get-url origin
fi

echo "Pushing branch 'main' and tags..."
git push -u origin main --tags
echo "[DONE] Pushed successfully."
