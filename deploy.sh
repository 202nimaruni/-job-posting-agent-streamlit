#!/bin/bash
set -euo pipefail
cd "$(dirname "$0")"
GH=".tools/gh_2.93.0_macOS_amd64/bin/gh"

if ! "$GH" auth status >/dev/null 2>&1; then
  echo "GitHub に未ログインです。ブラウザで認証してください..."
  "$GH" auth login -h github.com -p https -w --skip-ssh-key
fi

REPO_NAME="kyujin-agent-morisy"
if ! "$GH" repo view "$REPO_NAME" >/dev/null 2>&1; then
  "$GH" repo create "$REPO_NAME" --public --source=. --remote=origin --description "求人作成AIエージェント モリシー"
  git push -u origin main
else
  git push -u origin main 2>/dev/null || git push origin main
fi

OWNER=$("$GH" api user -q .login)
echo ""
echo "=== GitHub リポジトリ ==="
echo "https://github.com/${OWNER}/${REPO_NAME}"
echo ""
echo "=== Streamlit デプロイ（このURLを開いて Deploy をクリック）==="
echo "https://share.streamlit.io/deploy?repository=${OWNER}/${REPO_NAME}&branch=main&mainModule=app.py"
open "https://share.streamlit.io/deploy?repository=${OWNER}/${REPO_NAME}&branch=main&mainModule=app.py"
