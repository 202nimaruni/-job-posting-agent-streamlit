"""OpenAI API を用いた求人作成エージェントの中核。

2段階で処理する:
  1) extract_job_info  : ユーザー入力 + 収集テキストから求人情報を構造化JSON化
  2) generate_job_posting : 抽出JSONから Indeed 用の求人本文(Markdown)を生成

APIキーは引数で受け取り、ログにも戻り値にも出力しない。
openai SDK があれば利用し、無ければ requests でフォールバックする。
"""

from __future__ import annotations

import json
import os
from typing import Any, Dict, List, Optional

import requests

from research import format_pages_for_prompt

DEFAULT_MODEL = os.environ.get("OPENAI_MODEL", "gpt-4.1-mini")
OPENAI_CHAT_URL = "https://api.openai.com/v1/chat/completions"


# --------------------------------------------------------------------------- #
# 低レベル: Chat Completions 呼び出し
# --------------------------------------------------------------------------- #
def _chat(
    *,
    api_key: str,
    system_prompt: str,
    user_prompt: str,
    model: str = DEFAULT_MODEL,
    temperature: float = 0.3,
    json_mode: bool = False,
    max_tokens: Optional[int] = None,
    timeout_s: int = 90,
) -> str:
    if not api_key:
        raise ValueError("OpenAI APIキーが未設定です。")

    messages = [
        {"role": "system", "content": system_prompt},
        {"role": "user", "content": user_prompt},
    ]

    # 1) openai SDK を優先
    try:
        from openai import OpenAI  # type: ignore

        client = OpenAI(api_key=api_key, timeout=timeout_s)
        kwargs: Dict[str, Any] = {
            "model": model,
            "messages": messages,
            "temperature": temperature,
        }
        if json_mode:
            kwargs["response_format"] = {"type": "json_object"}
        if max_tokens:
            kwargs["max_tokens"] = max_tokens
        resp = client.chat.completions.create(**kwargs)
        return (resp.choices[0].message.content or "").strip()
    except ImportError:
        pass  # SDK 未インストール → requests へ
    except Exception:
        # SDK 呼び出しで失敗した場合も requests で再試行
        pass

    # 2) requests フォールバック
    payload: Dict[str, Any] = {
        "model": model,
        "messages": messages,
        "temperature": temperature,
    }
    if json_mode:
        payload["response_format"] = {"type": "json_object"}
    if max_tokens:
        payload["max_tokens"] = max_tokens

    res = requests.post(
        OPENAI_CHAT_URL,
        headers={
            "Authorization": f"Bearer {api_key}",
            "Content-Type": "application/json",
        },
        json=payload,
        timeout=timeout_s,
    )
    res.raise_for_status()
    data = res.json()
    return (data.get("choices") or [{}])[0].get("message", {}).get("content", "").strip()


def _safe_json(content: str) -> Dict[str, Any]:
    text = (content or "").strip()
    if not text:
        return {}
    try:
        return json.loads(text)
    except Exception:
        pass
    start, end = text.find("{"), text.rfind("}")
    if start >= 0 and end > start:
        try:
            return json.loads(text[start : end + 1])
        except Exception:
            return {}
    return {}


# --------------------------------------------------------------------------- #
# 入力整形
# --------------------------------------------------------------------------- #
def _user_input_summary(payload: Dict[str, Any]) -> str:
    def g(k: str) -> str:
        v = payload.get(k)
        if isinstance(v, list):
            return " / ".join(str(x) for x in v if str(x).strip())
        return str(v).strip() if v else ""

    lines = [
        f"企業名: {g('company_name')}",
        f"職種: {g('job_title')}",
        f"地域: {g('area')}",
        f"参照URL: {g('source_url')}",
        f"ターゲット・訴求メモ: {g('target_note')}",
        f"補足メモ・議事録: {g('additional_notes')}",
        f"雇用形態(任意入力): {g('employment_type')}",
        f"給与(任意入力): {g('salary_range')}",
        f"リモート(任意入力): {g('remote_policy')}",
        f"募集背景(任意入力): {g('background')}",
        f"仕事内容(任意入力): {g('work_description')}",
        f"必須要件(任意入力): {g('requirements_must')}",
        f"歓迎要件(任意入力): {g('requirements_nice')}",
        f"求める人物像(任意入力): {g('persona')}",
        f"働く環境(任意入力): {g('environment')}",
        f"勤務時間(任意入力): {g('working_hours')}",
        f"休日休暇(任意入力): {g('holidays')}",
        f"選考フロー(任意入力): {g('selection_flow')}",
        f"応募方法(任意入力): {g('apply_method')}",
    ]
    return "\n".join(lines)


# --------------------------------------------------------------------------- #
# 3-1. 情報抽出ステップ
# --------------------------------------------------------------------------- #
EXTRACT_SYSTEM_PROMPT = """あなたは日本の採用広告に精通した情報整理アシスタントです。
ユーザー入力と、企業サイトから取得したテキストをもとに、求人作成に必要な情報を構造化します。

厳守するルール:
- 確認できない情報を勝手に断定しない。創作・推測で埋めない。
- 確実な根拠がない項目は空文字 "" のままにする。
- 不明な重要項目は unknowns 配列に日本語で列挙する。
- 公式サイト情報を最優先する。求人媒体情報より公式情報を優先する。
- ユーザー入力と公式情報が矛盾する場合は warnings 配列に記載する。
- 各セクションの confidence は high / medium / low で評価する。
- 出力は指定したJSONスキーマのみ。前後に説明文やコードブロック記号を付けない。"""

EXTRACT_USER_TEMPLATE = """# ユーザー入力
{user_input}

# 取得した企業サイトのテキスト（公式情報。空の場合あり）
{research_text}

# 出力するJSONスキーマ
{{
  "company": {{
    "input_company_name": "",
    "article_company_name_policy": "hide_or_show",
    "referral_company_name": "",
    "business_summary": "",
    "official_name_candidates": [],
    "confidence": "high|medium|low"
  }},
  "job": {{
    "title": "",
    "employment_type": "",
    "job_summary": "",
    "main_tasks": [],
    "appeal_points": [],
    "target_persona": "",
    "required_qualifications": [],
    "welcome_conditions": []
  }},
  "location": {{
    "postal_code": "",
    "prefecture": "",
    "city_area": "",
    "street": "",
    "building": "",
    "access": [],
    "remote_work": "",
    "smoking_policy": "",
    "confidence": "high|medium|low"
  }},
  "salary": {{
    "salary_text": "",
    "fixed_overtime": "",
    "allowances": [],
    "raise_bonus": "",
    "confidence": "high|medium|low"
  }},
  "work_conditions": {{
    "working_hours": "",
    "average_monthly_hours": "",
    "holidays": "",
    "trial_period": "",
    "social_insurance": "",
    "benefits": []
  }},
  "sources": [
    {{ "url": "", "used_for": [] }}
  ],
  "unknowns": [],
  "warnings": []
}}

# 指示
- input_company_name にはユーザー入力の企業名を入れる。
- article_company_name_policy はユーザー設定に従い "hide" または "show" を入れる（指示: {company_policy}）。
- referral_company_name はユーザー指定があればそれを、なければ空のままにする（指示値: {referral_value}）。
- 取得テキストの根拠があるURLを sources に入れ、used_for に「給与」「勤務地」などの用途を入れる。
- 固定残業代の有無・試用期間・正式法人名・休日・給与・勤務地など、確証がないものは unknowns に必ず入れる。
JSONのみを出力してください。"""


def extract_job_info(
    payload: Dict[str, Any],
    research: Dict[str, Any],
    *,
    api_key: str,
    model: str = DEFAULT_MODEL,
) -> Dict[str, Any]:
    research_text = format_pages_for_prompt(research) if research else ""
    if not research_text:
        research_text = "(取得できた公式情報はありません。ユーザー入力のみで判断してください。)"

    hide = bool(payload.get("hide_company_name_in_article"))
    company_policy = "hide" if hide else "show"
    referral_value = str(payload.get("referral_company_name") or "").strip()

    user_prompt = EXTRACT_USER_TEMPLATE.format(
        user_input=_user_input_summary(payload),
        research_text=research_text,
        company_policy=company_policy,
        referral_value=referral_value or "(未指定)",
    )

    content = _chat(
        api_key=api_key,
        system_prompt=EXTRACT_SYSTEM_PROMPT,
        user_prompt=user_prompt,
        model=model,
        temperature=0.2,
        json_mode=True,
        max_tokens=2000,
    )
    data = _safe_json(content)
    if not isinstance(data, dict):
        data = {}

    # 後段で使う決定的な値を補完
    data.setdefault("company", {})
    if isinstance(data["company"], dict):
        data["company"].setdefault("input_company_name", payload.get("company_name") or "")
        data["company"]["article_company_name_policy"] = company_policy
        if referral_value:
            data["company"]["referral_company_name"] = referral_value
    data.setdefault("unknowns", [])
    data.setdefault("warnings", [])
    data.setdefault("sources", [])
    return data


# --------------------------------------------------------------------------- #
# 3-2. Indeed 求人本文生成ステップ
# --------------------------------------------------------------------------- #
WRITER_SYSTEM_PROMPT = """あなたはIndeed掲載に精通した日本語の求人ライターです。
抽出済みの求人情報JSONをもとに、Indeed用の求人本文をMarkdownで作成します。

# 出力フォーマット（この構成・見出しを厳守）
【求人キャッチコピー】
（1〜2行の魅力的なコピー）

【勤務地】
・郵便番号：
・都道府県・市区町村・町域：
・丁目・番地・号：
・建物名・階数：

【給与】
【勤務形態】
【平均所定労働時間（1か月当たり）】
【勤務時間・曜日】
【社会保険】
【試用期間】

【募集要項】

■仕事内容
■アピールポイント
■求める人材
■休暇・休日
■勤務地の補足
■アクセス
■給与の補足
■待遇・福利厚生
■その他

# 本文ルール
- スマホで読みやすく、1段落を長くしすぎない。箇条書きを適度に使う。
- 事実と異なる誇張はしない。確証がない情報は本文に書かない。
- 本文中に「不明」「要確認」「※」などの確認待ち表現を絶対に書かない。
- 年齢・性別・国籍・属性を限定する表現は使わない。
  「20代歓迎」「女性歓迎」「主婦歓迎」などは禁止。
  指定があっても安全な表現へ言い換える（例:「20代活躍中」→「若手社員も活躍中」）。
- 職種に応じて自然な訴求に変える:
  - 看護師: 患者対応、専門性、日勤、予約制、ノルマなし など
  - カスタマーサクセス: SaaS、既存顧客、活用支援、アップセル、業務改善 など
  - キャリアアドバイザー: 人材支援、面談、伴走、チーム連携 など
  - ピットクルー: 未経験歓迎、手に職、資格取得、車、残業少なめ など
- 情報が無い項目は、その見出しを省略せず、分かっている範囲で自然に記述する。
  どうしても書けない場合は当たり障りのない一般的な案内に留め、未確定の断定はしない。

# 企業名の扱い
- article_company_name_policy が "hide" の場合、本文中（キャッチ〜各見出し）に企業名・法人名・サービス名を一切出さない。
- "show" の場合は本文中に企業名を自然に含めてよい。
- いずれの場合も、本文の最後に必ず次の1文を独立行で入れる:
  「この求人は{referral_name}の依頼を受けて行う職業紹介のための求人です。」
- 上記の {referral_name} は必ずそのまま使う（hide設定でもこの文言にだけは企業名を入れる）。

出力はMarkdownの求人本文のみ。前置きや解説は不要。"""

WRITER_USER_TEMPLATE = """# 抽出済み求人情報(JSON)
{extracted_json}

# 本文最後に入れる職業紹介文言の企業名
{referral_name}

# 企業名表示ポリシー
{policy}

上記をもとに、指定フォーマットのIndeed求人本文をMarkdownで作成してください。"""


def _resolve_referral_name(payload: Dict[str, Any], extracted: Dict[str, Any]) -> str:
    referral = str(payload.get("referral_company_name") or "").strip()
    if not referral:
        company = extracted.get("company", {}) if isinstance(extracted, dict) else {}
        referral = str(company.get("referral_company_name") or "").strip()
    if not referral:
        referral = str(payload.get("company_name") or "").strip()
    return referral or "弊社"


def generate_job_posting(
    extracted: Dict[str, Any],
    payload: Dict[str, Any],
    *,
    api_key: str,
    model: str = DEFAULT_MODEL,
) -> str:
    hide = bool(payload.get("hide_company_name_in_article"))
    policy = "hide（本文中は企業名を出さない）" if hide else "show（本文中に企業名を出してよい）"
    referral_name = _resolve_referral_name(payload, extracted)

    user_prompt = WRITER_USER_TEMPLATE.format(
        extracted_json=json.dumps(extracted, ensure_ascii=False, indent=2),
        referral_name=referral_name,
        policy=policy,
    )
    system_prompt = WRITER_SYSTEM_PROMPT.replace("{referral_name}", referral_name)

    content = _chat(
        api_key=api_key,
        system_prompt=system_prompt,
        user_prompt=user_prompt,
        model=model,
        temperature=0.5,
        max_tokens=2500,
    )
    return content.strip()


# --------------------------------------------------------------------------- #
# オーケストレーション
# --------------------------------------------------------------------------- #
def build_job_posting(
    payload: Dict[str, Any],
    research: Dict[str, Any],
    *,
    api_key: str,
    model: str = DEFAULT_MODEL,
) -> Dict[str, Any]:
    """抽出→本文生成を実行し、本文・公開前確認事項・参照URLをまとめて返す。"""
    extracted = extract_job_info(payload, research, api_key=api_key, model=model)
    markdown = generate_job_posting(extracted, payload, api_key=api_key, model=model)

    unknowns = extracted.get("unknowns") or []
    warnings = extracted.get("warnings") or []

    # 参照URL: 取得ページ + 抽出結果の sources をマージ
    source_urls: List[str] = []
    for p in (research or {}).get("pages", []):
        u = p.get("url")
        if u and u not in source_urls:
            source_urls.append(u)
    for s in extracted.get("sources", []) or []:
        if isinstance(s, dict):
            u = s.get("url")
            if u and u not in source_urls:
                source_urls.append(u)

    return {
        "markdown": markdown,
        "extracted": extracted,
        "unknowns": [str(x) for x in unknowns if str(x).strip()],
        "warnings": [str(x) for x in warnings if str(x).strip()],
        "source_urls": source_urls,
    }
