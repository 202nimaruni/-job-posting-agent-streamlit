from __future__ import annotations

from dataclasses import dataclass
from typing import List, Sequence


@dataclass(frozen=True)
class Question:
    key: str
    label: str
    hint: str
    field_type: str  # text | textarea | select | multiselect | bullets | checkbox
    presets: Sequence[str] = ()
    required: bool = True


# 「（指定なし）」を表す共通ラベル。payload化時に空文字へ変換する。
UNSPECIFIED = "（指定なし）"


# --- Phase 1: 求人作成エージェント用の最小入力（先頭に配置） ---
AGENT_QUESTIONS: List[Question] = [
    Question("company_name", "企業名", "正式名称またはサービス名", "text"),
    Question("job_title", "職種", "例：看護師 / カスタマーサクセス / ピットクルー", "text"),
    Question("area", "地域", "例：東京都渋谷区 / 大阪市北区", "text"),
    Question(
        "source_url",
        "企業URLまたは採用ページURL",
        "公式サイト・採用ページのURL（複数ページを自動で調査します）",
        "text",
    ),
    Question(
        "target_note",
        "ターゲット・訴求メモ（任意）",
        "誰に届けたいか、押し出したい魅力など",
        "textarea",
        required=False,
    ),
    Question(
        "hide_company_name_in_article",
        "求人本文内に企業名を出さない",
        "チェックすると本文中は企業名を伏せ、最後の職業紹介文言にのみ正式名称を入れます",
        "checkbox",
        required=False,
    ),
    Question(
        "referral_company_name",
        "職業紹介文言に入れる正式社名（任意）",
        "「この求人は〇〇の依頼を受けて…」の〇〇。未入力なら企業名を使用",
        "text",
        required=False,
    ),
    Question(
        "additional_notes",
        "議事録・担当者メモ・補足情報（任意）",
        "ヒアリング内容や補足をそのまま貼り付けてOK",
        "textarea",
        required=False,
    ),
]


# --- 既存の詳細入力（すべて任意。未入力でも生成可能） ---
DETAIL_QUESTIONS: List[Question] = [
    Question(
        "employment_type",
        "雇用形態（任意）",
        "",
        "select",
        (UNSPECIFIED, "正社員", "契約社員", "業務委託", "アルバイト・パート", "インターン"),
        required=False,
    ),
    Question("salary_range", "給与（任意）", "例：月給30万円〜45万円", "text", required=False),
    Question(
        "remote_policy",
        "リモート（任意）",
        "",
        "select",
        (UNSPECIFIED, "フルリモート", "ハイブリッド", "出社", "応相談"),
        required=False,
    ),
    Question("background", "募集背景（任意）", "なぜ今、この職種を募集するのか", "textarea", required=False),
    Question("work_description", "仕事内容（任意）", "具体的な業務・期待する成果", "textarea", required=False),
    Question(
        "requirements_must",
        "必須要件（任意）",
        "1行につき1項目（改行区切り）",
        "bullets",
        (
            "社会人経験2年以上",
            "ビジネスレベルのコミュニケーション力",
            "基本的なPCスキル",
        ),
        required=False,
    ),
    Question(
        "requirements_nice",
        "歓迎要件（任意）",
        "1行につき1項目",
        "bullets",
        ("業界経験", "マネジメント経験", "英語力"),
        required=False,
    ),
    Question("persona", "求める人物像（任意）", "価値観・スタンス・働き方", "textarea", required=False),
    Question("environment", "働く環境・チーム（任意）", "体制・雰囲気・支援", "textarea", required=False),
    Question("working_hours", "勤務時間（任意）", "例：9:00-18:00（休憩1h）", "text", required=False),
    Question("holidays", "休日休暇（任意）", "例：週休2日制、祝日、年末年始", "text", required=False),
    Question(
        "selection_flow",
        "選考フロー（任意）",
        "",
        "select",
        (
            UNSPECIFIED,
            "書類選考 → 面接1回 → 内定",
            "書類選考 → 面接2回 → 内定",
            "カジュアル面談 → 書類 → 面接 → 内定",
        ),
        required=False,
    ),
    Question(
        "apply_method",
        "応募方法（任意）",
        "",
        "select",
        (
            UNSPECIFIED,
            "応募フォームよりご応募ください",
            "メールでのご応募",
            "採用ページよりご応募ください",
        ),
        required=False,
    ),
]


QUESTIONS: List[Question] = AGENT_QUESTIONS + DETAIL_QUESTIONS

# 求人生成に最低限必要な必須キー
REQUIRED_KEYS: List[str] = [q.key for q in QUESTIONS if q.required]
