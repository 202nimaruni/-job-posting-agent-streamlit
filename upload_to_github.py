#!/usr/bin/env python3
"""GitHub API でリポジトリ作成＋ファイル一括アップロード"""
from __future__ import annotations

import base64
import os
import sys
from pathlib import Path

import requests

REPO_NAME = "kyujin-agent-morisy"
ROOT = Path(__file__).resolve().parent

FILES = [
    "app.py",
    "prompts.py",
    "questions.py",
    "ui.py",
    "thumbnail.py",
    "requirements.txt",
    "README.md",
    "sample_input_beauty_clinic.md",
    ".streamlit/config.toml",
    "assets/logo.svg",
]


def token() -> str:
    t = os.environ.get("GITHUB_TOKEN", "").strip()
    if not t:
        env_path = ROOT / ".env"
        if env_path.exists():
            for line in env_path.read_text(encoding="utf-8").splitlines():
                if line.startswith("GITHUB_TOKEN="):
                    t = line.split("=", 1)[1].strip().strip('"').strip("'")
                    break
    if not t:
        print("GITHUB_TOKEN が未設定です。", file=sys.stderr)
        sys.exit(1)
    return t


def api(headers: dict) -> tuple[str, dict]:
    r = requests.get("https://api.github.com/user", headers=headers, timeout=30)
    r.raise_for_status()
    login = r.json()["login"]
    return login, headers


def ensure_repo(login: str, headers: dict) -> None:
    url = f"https://api.github.com/repos/{login}/{REPO_NAME}"
    r = requests.get(url, headers=headers, timeout=30)
    if r.status_code == 200:
        return
    r = requests.post(
        "https://api.github.com/user/repos",
        headers=headers,
        json={
            "name": REPO_NAME,
            "description": "求人作成AIエージェント モリシー",
            "private": False,
            "auto_init": False,
        },
        timeout=30,
    )
    r.raise_for_status()


def upload_file(login: str, path: str, content: bytes, headers: dict) -> None:
    url = f"https://api.github.com/repos/{login}/{REPO_NAME}/contents/{path}"
    body = {
        "message": f"Add {path}",
        "content": base64.b64encode(content).decode("ascii"),
    }
    r = requests.get(url, headers=headers, timeout=30)
    if r.status_code == 200:
        body["sha"] = r.json()["sha"]
        body["message"] = f"Update {path}"
    r = requests.put(url, headers=headers, json=body, timeout=60)
    r.raise_for_status()


def main() -> None:
    headers = {
        "Authorization": f"Bearer {token()}",
        "Accept": "application/vnd.github+json",
        "X-GitHub-Api-Version": "2022-11-28",
    }
    login, headers = api(headers)
    ensure_repo(login, headers)
    for rel in FILES:
        p = ROOT / rel
        upload_file(login, rel, p.read_bytes(), headers)
        print(f"OK: {rel}")
    print(f"\nhttps://github.com/{login}/{REPO_NAME}")
    print(
        f"https://share.streamlit.io/deploy?repository={login}/{REPO_NAME}"
        "&branch=main&mainModule=app.py"
    )


if __name__ == "__main__":
    main()
