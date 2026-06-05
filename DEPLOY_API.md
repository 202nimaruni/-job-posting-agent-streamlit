# DEPLOY_API.md — Morisea 求人生成バックエンドAPI デプロイ手順

FastAPI 製バックエンド（`api_server.py`）を **Render（第一候補）** または **Railway** に
デプロイし、本番APIのURLを発行するための手順です。

- フロント（`202nimaruni.github.io` の `app.js` / `index.html` / `styles.css`）は**変更しません**。
- OpenAI APIキーは**サーバーの環境変数のみ**で管理します。**ファイルには絶対に書きません。**

---

## 0. 構成

| ファイル | 役割 |
|---|---|
| `api_server.py` | FastAPIアプリ（`GET /health`, `POST /api/generate-job`） |
| `research.py` | サーバー側でのURL取得・複数ページ巡回 |
| `job_writer.py` | 情報抽出JSON → Indeed求人本文生成 |
| `requirements-api.txt` | API用の依存（`streamlit`/`Pillow` を含まない軽量版） |
| `test_api_request.json` | 動作確認用の入力サンプル |

リポジトリ：`202nimaruni/-job-posting-agent-streamlit`（branch: `main`）

---

## 1. Render でのデプロイ（第一候補）

1. https://render.com にログイン →「New +」→「**Web Service**」
2. リポジトリを接続：**`202nimaruni/-job-posting-agent-streamlit`**
3. 設定：

   | 項目 | 値 |
   |---|---|
   | **Service type** | Web Service |
   | **Branch** | `main` |
   | **Runtime** | Python 3 |
   | **Build command** | `pip install -r requirements-api.txt` |
   | **Start command** | `uvicorn api_server:app --host 0.0.0.0 --port $PORT` |

4. **Environment variables**（Settings → Environment）：

   ```
   OPENAI_API_KEY=sk-...        ← 実際のキーをRenderの管理画面に直接入力（ファイルには書かない）
   ALLOWED_ORIGINS=https://202nimaruni.github.io
   ```

   > ローカルでフロントを試す場合は、`ALLOWED_ORIGINS` に
   > `https://202nimaruni.github.io,http://127.0.0.1:5500,http://localhost:5173`
   > のようにカンマ区切りで追加できます（未設定時は既定の開発用オリジンも許可されます）。

5. 「Create Web Service」→ ビルド＆デプロイ完了を待つ
6. 発行されたURL（例：`https://morisea-job-agent-api.onrender.com`）を控える

> 補足：`$PORT` は Render が自動で割り当てます。Start command 内の `$PORT` はそのまま使用してください。

---

## 2. デプロイ後の動作確認

`<render-api-url>` を実際のURLに置き換えて実行します。

### 2-1. ヘルスチェック

```bash
curl https://<render-api-url>/health
```

期待値：

```json
{
  "ok": true,
  "service": "morisea-job-agent-api"
}
```

### 2-2. 求人生成テスト

`test_api_request.json` をローカルに置いた状態で実行：

```bash
curl -X POST https://<render-api-url>/api/generate-job \
  -H "Content-Type: application/json" \
  -d @test_api_request.json
```

確認ポイント：

- [ ] `ok` が `true` になる
- [ ] `job_post_markdown` に求人本文が入っている
- [ ] `unknowns` が配列で返る
- [ ] `warnings` が配列で返る
- [ ] `sources` が配列で返る（`{ "url": ..., "used_for": [...] }`）
- [ ] `errors` が配列で返る
- [ ] **APIキーがレスポンスに含まれない**（`sk-` 文字列が無い）

> `ok: false` かつ `errors` に「OPENAI_API_KEY が設定されていません」が出る場合、
> Render の Environment variables に `OPENAI_API_KEY` が設定されていません。

---

## 3. Railway を使う場合（補足）

Render と同等の構成で動作します。

1. https://railway.app →「New Project」→「Deploy from GitHub repo」→ `202nimaruni/-job-posting-agent-streamlit`
2. **Start command**：

   ```
   uvicorn api_server:app --host 0.0.0.0 --port $PORT
   ```

   - ビルドは `requirements-api.txt` を使用（必要に応じて Nixpacks の設定や
     `pip install -r requirements-api.txt` を指定）。
3. **環境変数**（Variables）：

   ```
   OPENAI_API_KEY
   ALLOWED_ORIGINS
   ```

   - `ALLOWED_ORIGINS` に `https://202nimaruni.github.io` を設定。
4. デプロイ後、Railway が発行するURLで「2. 動作確認」と同じ手順を実施。

> Railway も `$PORT` を自動注入するため、Start command の `$PORT` はそのまま使用します。

---

## 4. セキュリティ注意

- `OPENAI_API_KEY` の値は **Render/Railway の管理画面にのみ**入力する。ファイル・コミット・ログに残さない。
- `.env` / `.streamlit/secrets.toml` はコミットしない（`.gitignore` 済み）。
- レスポンス・サーバーログにAPIキーを出力しない実装になっている（`api_server.py`）。

---

## 5. 次のステップ

本番APIのURLが確定したら、次は **Morisea フロント（`app.js`）に `backendApiUrl` 設定欄と
`generateViaBackend()` を最小差分で追加**し、生成ボタンをこのAPIへ向けます
（`app.js` / `index.html` / `styles.css` は別リポジトリ `202nimaruni.github.io` にあるため、
その作業時に別途clone・編集します）。本手順の段階ではフロントは変更しません。
