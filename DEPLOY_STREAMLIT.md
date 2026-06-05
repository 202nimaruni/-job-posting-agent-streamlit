# Streamlit版 デプロイ手順書（本番化）

求人作成エージェント「モリシー」Streamlit版を **Streamlit Community Cloud** に公開するための手順です。
本番URLは GitHub Pages（`https://202nimaruni.github.io/`）ではなく、ここで発行される
`https://<アプリ名>.streamlit.app` を新しい本番URLとします。

> GitHub Pages版（静的HTML + `app.js`）はレガシーとして残します。本手順では一切変更しません。

---

## 0. 前提

- 対象コード（同一プロジェクト内）:
  - `app.py`（メインファイル）
  - `research.py`（サーバー側でのURL取得・複数ページ巡回）
  - `job_writer.py`（情報抽出JSON → Indeed求人本文生成）
  - `questions.py` / `prompts.py` / `thumbnail.py` / `ui.py`
  - `requirements.txt` / `.streamlit/config.toml`
- 必要なもの:
  - GitHubアカウント
  - OpenAI APIキー（`sk-...`）
  - Streamlit Community Cloud アカウント（GitHubでログイン可）

---

## 1. ローカル動作の最終確認

```bash
cd "求人作成エージェントモリシー"
python3 -m venv .venv          # 初回のみ
source .venv/bin/activate
pip install -r requirements.txt
streamlit run app.py
```

ブラウザで `http://localhost:8501` が開き、以下が動けばOK:

- 企業名・職種・地域・URL の4項目だけで「求人を生成」まで進める
- APIキー未設定時は画面でキー入力を求められる
- 生成後に「公開前確認事項」「参照情報」が本文の外に表示される

---

## 2. GitHubへpush（新規リポジトリ）

> 既存の `202nimaruni.github.io` リポジトリには **混ぜないでください**（別アプリのため）。
> 新規リポジトリ名候補: **`job-posting-agent-streamlit`**（他に `morisy-streamlit` など）。

### 2-1. コミット対象の確認

`.gitignore` で以下が除外されていることを確認（APIキー等の漏洩防止）:

```
.venv/
.tools/
__pycache__/
*.pyc
.env
.streamlit/secrets.toml      # ← 実シークレットは絶対にコミットしない
.DS_Store
```

> `.streamlit/secrets.toml.example` はサンプルなのでコミットしてOKです。
> 不要なら `deploy-package.zip` はコミットしなくて構いません。

### 2-2. リモート作成とpush

GitHub上で空のリポジトリ（README等チェックなし）を作成してから:

```bash
cd "求人作成エージェントモリシー"
git add app.py research.py job_writer.py questions.py prompts.py thumbnail.py ui.py \
        requirements.txt README.md .streamlit/config.toml .streamlit/secrets.toml.example \
        DEPLOY_STREAMLIT.md TEST_CASES.md .gitignore assets
git commit -m "Streamlit版 求人作成エージェントを本番化（URL調査+LLM生成）"
git branch -M main
git remote add origin https://github.com/<あなたのユーザー名>/job-posting-agent-streamlit.git
git push -u origin main
```

---

## 3. Streamlit Community Cloud でデプロイ

1. https://share.streamlit.io を開き、**GitHubでログイン**
2. **「Create app」→「Deploy a public app from GitHub」** を選択
3. 次を指定:
   - **Repository**: `<ユーザー名>/job-posting-agent-streamlit`
   - **Branch**: `main`
   - **Main file path**: `app.py`
   - **App URL（任意）**: 例 `morisy-job-agent` → `https://morisy-job-agent.streamlit.app`
4. **「Deploy」** をクリック → 数分でビルド完了

---

## 4. Secrets（OPENAI_API_KEY）の設定

APIキーをコードに書かず、Secretsで管理します（画面・ログにも出ません）。

1. デプロイ後、アプリ右下メニュー **「⋮」→「Settings」→「Secrets」** を開く
2. 次を貼り付けて保存:

```toml
OPENAI_API_KEY = "sk-xxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxx"
# 任意: OPENAI_MODEL = "gpt-4.1-mini"
```

3. 保存すると自動で再起動し、設定が反映されます。

> 仕組み: アプリ側は `環境変数 → st.secrets → 画面入力` の順でキーを解決します（`app.py` の `_preconfigured_key()` / `_get_api_key()`）。
> Secretsを設定すると画面のキー入力欄は自動的に非表示になります。
> Secretsを設定しない運用（利用者が各自キーを入力）も可能です。

---

## 5. デプロイ後の動作確認

- [ ] アプリURLが開き、ヘッダー「求人を、迷わず作る。」が表示される
- [ ] 企業名・職種・地域・URLの4項目だけで「求人を生成」が成功する
- [ ] URL取得に失敗しても（CORS対象外/ログイン必須等）、ユーザー入力だけで生成される
- [ ] 企業名「非表示」設定が本文に反映される（本文中に社名が出ない）
- [ ] 本文末尾に「この求人は〇〇の依頼を受けて行う職業紹介のための求人です。」が入り、〇〇に社名が入る
- [ ] 「公開前確認事項」「参照情報」が本文の外に表示される
- [ ] Markdownダウンロードが動く
- [ ] サムネイル生成β版は `expander` 内に隠れており、通常フローを邪魔しない
- [ ] 画面・ログにAPIキーが表示されない
- [ ] `TEST_CASES.md` の3ケースを実行して期待挙動を満たす

---

## 6. トラブル時の確認ポイント

| 症状 | 確認・対処 |
|---|---|
| `ModuleNotFoundError` | `requirements.txt` に該当ライブラリがあるか。push漏れがないか |
| 生成時に認証エラー | Secretsの `OPENAI_API_KEY` が正しいか。先頭/末尾の空白・改行に注意 |
| URL取得が常に失敗 | 対象サイトがbot対策/ログイン必須の可能性。ユーザー入力＋メモで補完して生成（仕様通り落ちない） |
| 生成が遅い/タイムアウト | ページ取得は最大5ページ。重い場合は `research.gather_company_info(max_pages=...)` を小さく |
| アプリがスリープ | Community Cloud無料枠は無アクセスで休止。再アクセスで自動復帰（初回は数十秒） |
| Secrets変更が効かない | Settings保存後の自動再起動を待つ。必要なら「Reboot app」 |
| ビルドは成功するが白画面 | ログ（Manage app → Logs）でPython例外を確認 |

---

## 7. GitHub Pages（レガシー）の扱い

- 現時点では **GitHub Pages版（`app.js`）は変更しません**。
- Streamlit版が安定したら、必要に応じて GitHub Pages のトップに
  「新しい求人作成AIはこちら → `https://<アプリ名>.streamlit.app`」のリンク追加を検討します（別タスク）。
- 既存利用者がいる可能性を考慮し、旧版はすぐには削除しません。
