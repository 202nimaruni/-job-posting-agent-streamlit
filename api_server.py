"""Morisea 求人作成エージェント用 バックエンドAPI（FastAPI）。

- GET  /health           : ヘルスチェック
- POST /api/generate-job : 求人情報を受け取り、research.py で調査し、
                           job_writer.build_job_posting() で Indeed 求人本文を生成して返す。

設計方針:
- OpenAI APIキーは必ずサーバー側の環境変数 OPENAI_API_KEY から読む。
  フロントから受け取らない。レスポンス・ログにも出さない。
- 入力は snake_case / camelCase / existing_fields(ネスト) のいずれでも受け取り、
  サーバー側で snake_case の payload に正規化する。
- 失敗時も可能な限り 200 で {"ok": false, ..., "errors": [...]} を返す。
"""

from __future__ import annotations

import os
from typing import Any, Dict, List, Optional

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel

import research
from job_writer import build_job_posting

SERVICE_NAME = "morisea-job-agent-api"

DEFAULT_ALLOWED_ORIGINS = [
    "https://202nimaruni.github.io",
    "http://localhost:3000",
    "http://localhost:5173",
    "http://localhost:8000",
    "http://127.0.0.1:5500",
]


def _allowed_origins() -> List[str]:
    env = os.environ.get("ALLOWED_ORIGINS", "").strip()
    if env:
        return [o.strip() for o in env.split(",") if o.strip()]
    return DEFAULT_ALLOWED_ORIGINS


app = FastAPI(title="Morisea Job Agent API", version="1.0.0")

app.add_middleware(
    CORSMiddleware,
    allow_origins=_allowed_origins(),
    allow_credentials=False,
    allow_methods=["GET", "POST", "OPTIONS"],
    allow_headers=["*"],
)


# --------------------------------------------------------------------------- #
# 入力スキーマ（柔軟に受けるため任意フィールド許可）
# --------------------------------------------------------------------------- #
class GenerateJobRequest(BaseModel):
    # 主要（snake_case / camelCase 両対応）
    company_name: Optional[str] = None
    companyName: Optional[str] = None
    job_title: Optional[str] = None
    jobTitle: Optional[str] = None
    area: Optional[str] = None
    source_url: Optional[str] = None
    jobUrl: Optional[str] = None
    target_note: Optional[str] = None
    targetNote: Optional[str] = None
    hide_company_name_in_article: Optional[bool] = None
    hideCompanyNameInArticle: Optional[bool] = None
    referral_company_name: Optional[str] = None
    referralCompanyName: Optional[str] = None
    additional_notes: Optional[str] = None
    additionalNotes: Optional[str] = None

    # 既存Moriseaのフォーム項目（トップレベル直送）
    employmentType: Optional[str] = None
    employment_type: Optional[str] = None
    salary: Optional[str] = None
    salary_range: Optional[str] = None
    workAddress: Optional[str] = None
    access: Optional[str] = None
    transfer: Optional[str] = None
    fixedOvertime: Optional[str] = None
    bonusRaise: Optional[str] = None
    workHours: Optional[str] = None
    working_hours: Optional[str] = None
    overtimeHours: Optional[str] = None
    holidays: Optional[str] = None
    benefits: Optional[str] = None
    trialPeriod: Optional[str] = None
    mainDuties: Optional[str] = None
    work_description: Optional[str] = None
    remote_policy: Optional[str] = None

    # ネスト形式
    existing_fields: Optional[Dict[str, Any]] = None

    class Config:
        extra = "allow"  # 未知フィールドが来ても落とさない


# --------------------------------------------------------------------------- #
# 正規化: 受信JSON → job_writer 用 payload(snake_case)
# --------------------------------------------------------------------------- #
def _first(*vals: Any) -> str:
    for v in vals:
        if v is None:
            continue
        s = str(v).strip()
        if s:
            return s
    return ""


def normalize_payload(req: GenerateJobRequest) -> Dict[str, Any]:
    raw = req.dict()
    ef = raw.get("existing_fields") or {}
    if not isinstance(ef, dict):
        ef = {}

    def pick(*keys: str) -> str:
        """top-level → existing_fields の順に最初の非空値を返す。"""
        candidates = []
        for k in keys:
            candidates.append(raw.get(k))
        for k in keys:
            candidates.append(ef.get(k))
        return _first(*candidates)

    company_name = pick("company_name", "companyName")
    job_title = pick("job_title", "jobTitle")
    area = pick("area")
    source_url = pick("source_url", "jobUrl")
    work_address = pick("workAddress", "work_address")

    # area が空なら勤務地住所で補完
    if not area:
        area = work_address

    # hide フラグ（bool。snake/camel どちらか True なら True）
    hide = bool(raw.get("hide_company_name_in_article") or raw.get("hideCompanyNameInArticle"))

    # job_writer が直接読まない詳細項目は additional_notes に集約して情報を失わない
    extra_lines: List[str] = []
    base_notes = pick("additional_notes", "additionalNotes")
    if base_notes:
        extra_lines.append(base_notes)

    detail_map = [
        ("勤務地住所", pick("workAddress", "work_address")),
        ("アクセス", pick("access")),
        ("転勤", pick("transfer")),
        ("固定残業代", pick("fixedOvertime", "fixed_overtime")),
        ("賞与・昇給", pick("bonusRaise", "bonus_raise")),
        ("残業時間", pick("overtimeHours", "overtime_hours")),
        ("福利厚生", pick("benefits")),
        ("試用期間", pick("trialPeriod", "trial_period")),
    ]
    for label, val in detail_map:
        if val:
            extra_lines.append(f"{label}: {val}")
    additional_notes = "\n".join(extra_lines)

    payload: Dict[str, Any] = {
        "company_name": company_name,
        "job_title": job_title,
        "area": area,
        "source_url": source_url,
        "target_note": pick("target_note", "targetNote"),
        "hide_company_name_in_article": hide,
        "referral_company_name": pick("referral_company_name", "referralCompanyName"),
        "additional_notes": additional_notes,
        # job_writer が _user_input_summary で読む詳細キー
        "employment_type": pick("employment_type", "employmentType"),
        "salary_range": pick("salary_range", "salary"),
        "remote_policy": pick("remote_policy"),
        "work_description": pick("work_description", "mainDuties"),
        "working_hours": pick("working_hours", "workHours"),
        "holidays": pick("holidays"),
        # 互換キー（旧テンプレ等）
        "position_title": job_title,
        "location": area,
        # 既定値（API経由では未指定）
        "background": "",
        "requirements_must": [],
        "requirements_nice": [],
        "persona": "",
        "environment": pick("benefits"),
        "selection_flow": "",
        "apply_method": "",
    }
    return payload


def _build_sources(result: Dict[str, Any]) -> List[Dict[str, Any]]:
    """source_urls と extracted.sources をマージして {url, used_for} の配列にする。"""
    by_url: Dict[str, List[str]] = {}
    order: List[str] = []

    extracted = result.get("extracted") or {}
    for s in extracted.get("sources", []) or []:
        if not isinstance(s, dict):
            continue
        url = str(s.get("url") or "").strip()
        if not url:
            continue
        used = s.get("used_for") or []
        used = [str(x) for x in used if str(x).strip()] if isinstance(used, list) else []
        if url not in by_url:
            by_url[url] = []
            order.append(url)
        for u in used:
            if u not in by_url[url]:
                by_url[url].append(u)

    for url in result.get("source_urls", []) or []:
        url = str(url).strip()
        if url and url not in by_url:
            by_url[url] = []
            order.append(url)

    return [{"url": u, "used_for": by_url[u]} for u in order]


def _empty_response(ok: bool, errors: List[str]) -> Dict[str, Any]:
    return {
        "ok": ok,
        "job_post_markdown": "",
        "extracted_json": {},
        "unknowns": [],
        "warnings": [],
        "sources": [],
        "errors": errors,
    }


# --------------------------------------------------------------------------- #
# エンドポイント
# --------------------------------------------------------------------------- #
@app.get("/health")
def health() -> Dict[str, Any]:
    return {"ok": True, "service": SERVICE_NAME}


@app.post("/api/generate-job")
def generate_job(req: GenerateJobRequest) -> Dict[str, Any]:
    api_key = os.environ.get("OPENAI_API_KEY", "").strip()
    if not api_key:
        return _empty_response(
            False,
            ["サーバーに OPENAI_API_KEY が設定されていません。環境変数を設定してください。"],
        )

    try:
        payload = normalize_payload(req)
    except Exception as e:
        return _empty_response(False, [f"入力の正規化に失敗しました: {e}"])

    if not payload.get("company_name") and not payload.get("job_title"):
        return _empty_response(
            False, ["company_name または job_title が必要です。"]
        )

    errors: List[str] = []

    # URL調査（失敗してもアプリは落とさない）
    research_result: Dict[str, Any] = {"pages": [], "errors": []}
    source_url = payload.get("source_url") or ""
    if source_url:
        try:
            research_result = research.gather_company_info(source_url, max_pages=5)
        except Exception as e:
            research_result = {"pages": [], "errors": [f"情報取得に失敗: {e}"]}
    errors.extend(research_result.get("errors", []) or [])

    # 求人本文生成
    try:
        result = build_job_posting(payload, research_result, api_key=api_key)
    except Exception as e:
        # 生成失敗時も取得済みの参照情報・エラーは返す
        resp = _empty_response(False, errors + [f"求人生成に失敗しました: {e}"])
        resp["sources"] = [
            {"url": u, "used_for": []} for u in research_result.get("pages", [])
        ]
        return resp

    # 生成後バリデーション: 再生成しても本文に禁止語が残った場合は ok:false とする。
    banned_remaining = result.get("banned_remaining") or []
    ok = True
    if banned_remaining:
        ok = False
        errors = errors + [
            "求人本文に確認待ち・推測表現が残ったため公開できません（再生成後も検出）: "
            + "、".join(banned_remaining)
        ]

    return {
        "ok": ok,
        "job_post_markdown": result.get("markdown", ""),
        "extracted_json": result.get("extracted", {}),
        "unknowns": result.get("unknowns", []),
        "warnings": result.get("warnings", []),
        "sources": _build_sources(result),
        "errors": errors,
    }
