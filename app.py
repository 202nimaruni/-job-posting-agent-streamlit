from __future__ import annotations

import base64
import os
from io import BytesIO
from typing import Any, Dict, List

import streamlit as st

import research
from job_writer import build_job_posting
from prompts import DEFAULT_TONES, to_job_posting_markdown  # to_job_posting_markdown はフォールバック用に残置
from questions import QUESTIONS, REQUIRED_KEYS, UNSPECIFIED, Question
from thumbnail import generate_thumbnail_candidates
from ui import inject_styles, progress_bar, render_header


def _init_state() -> None:
    if "step" not in st.session_state:
        st.session_state.step = 0
    if "answers" not in st.session_state:
        st.session_state.answers: Dict[str, Any] = {}
    if "tone_index" not in st.session_state:
        st.session_state.tone_index = 0
    if "generated" not in st.session_state:
        st.session_state.generated = ""
    if "unknowns" not in st.session_state:
        st.session_state.unknowns: List[str] = []
    if "warnings" not in st.session_state:
        st.session_state.warnings: List[str] = []
    if "source_urls" not in st.session_state:
        st.session_state.source_urls: List[str] = []
    if "thumb_candidates" not in st.session_state:
        st.session_state.thumb_candidates: List[Dict[str, Any]] = []
    if "thumb_selected" not in st.session_state:
        st.session_state.thumb_selected = 0


def _parse_bullets(text: str) -> List[str]:
    return [line.strip() for line in text.splitlines() if line.strip()]


def _render_field(q: Question) -> Any:
    current = st.session_state.answers.get(q.key)
    if q.field_type == "text":
        return st.text_input(q.label, value=current or "", placeholder=q.hint or None)
    if q.field_type == "textarea":
        return st.text_area(q.label, value=current or "", height=140, placeholder=q.hint or None)
    if q.field_type == "checkbox":
        return st.checkbox(q.label, value=bool(current))
    if q.field_type == "select":
        options = list(q.presets)
        idx = options.index(current) if current in options else 0
        return st.selectbox(q.label, options, index=idx)
    if q.field_type == "bullets":
        default = "\n".join(current) if isinstance(current, list) else (current or "")
        text = st.text_area(q.label, value=default, height=120, placeholder=q.hint or None)
        presets = st.multiselect("よく使う項目から追加", list(q.presets), default=[])
        merged = _parse_bullets(text)
        for p in presets:
            if p not in merged:
                merged.append(p)
        return merged
    return st.text_input(q.label, value=current or "")


def _validate(q: Question, value: Any) -> bool:
    if not q.required:
        return True
    if q.field_type == "bullets":
        return bool(value)
    if q.field_type == "checkbox":
        return True
    return bool(str(value).strip())


def _required_filled() -> bool:
    a = st.session_state.answers
    for key in REQUIRED_KEYS:
        v = a.get(key)
        if isinstance(v, list):
            if not v:
                return False
        elif not str(v or "").strip():
            return False
    return True


def _clean_select(value: Any) -> Any:
    return "" if value == UNSPECIFIED else value


def _payload() -> Dict[str, Any]:
    a = st.session_state.answers
    return {
        # 新エージェント入力
        "company_name": a.get("company_name"),
        "job_title": a.get("job_title"),
        "area": a.get("area"),
        "source_url": a.get("source_url"),
        "target_note": a.get("target_note"),
        "hide_company_name_in_article": bool(a.get("hide_company_name_in_article")),
        "referral_company_name": a.get("referral_company_name"),
        "additional_notes": a.get("additional_notes"),
        # 既存詳細（任意）
        "employment_type": _clean_select(a.get("employment_type")),
        "salary_range": a.get("salary_range"),
        "remote_policy": _clean_select(a.get("remote_policy")),
        "background": a.get("background"),
        "work_description": a.get("work_description"),
        "requirements_must": a.get("requirements_must") or [],
        "requirements_nice": a.get("requirements_nice") or [],
        "persona": a.get("persona"),
        "environment": a.get("environment"),
        "working_hours": a.get("working_hours"),
        "holidays": a.get("holidays"),
        "selection_flow": _clean_select(a.get("selection_flow")),
        "apply_method": _clean_select(a.get("apply_method")),
        # 互換: 旧テンプレートが参照するキー
        "position_title": a.get("job_title"),
        "location": a.get("area"),
    }


def _preconfigured_key() -> str:
    """環境変数 / Streamlit Secrets に設定済みのキーを返す（画面入力は含めない）。"""
    env_key = os.environ.get("OPENAI_API_KEY", "").strip()
    if env_key:
        return env_key
    try:
        secret_key = str(st.secrets.get("OPENAI_API_KEY", "") or "").strip()
        if secret_key:
            return secret_key
    except Exception:
        # secrets.toml が無いローカル環境では例外になり得るため握りつぶす
        pass
    return ""


def _get_api_key() -> str:
    """APIキーの解決順: 環境変数 → Streamlit Secrets → 画面入力。値は表示しない。"""
    pre = _preconfigured_key()
    if pre:
        return pre
    return str(st.session_state.get("openai_api_key", "") or "").strip()


def _run_generation(api_key: str) -> None:
    payload = _payload()
    research_result: Dict[str, Any] = {"pages": [], "errors": []}

    source_url = str(payload.get("source_url") or "").strip()
    if source_url:
        with st.spinner("企業サイトを調査しています（複数ページを取得中）..."):
            try:
                research_result = research.gather_company_info(source_url, max_pages=5)
            except Exception as e:
                research_result = {"pages": [], "errors": [f"情報取得に失敗: {e}"]}

    with st.spinner("求人情報を整理し、Indeed用求人票を作成しています..."):
        result = build_job_posting(payload, research_result, api_key=api_key)

    st.session_state.generated = result.get("markdown", "")
    st.session_state.unknowns = result.get("unknowns", [])
    st.session_state.warnings = result.get("warnings", [])
    st.session_state.source_urls = result.get("source_urls", [])
    # 取得エラーも参照情報として保持
    st.session_state.research_errors = research_result.get("errors", [])
    st.session_state.step = len(QUESTIONS) + 1


def _question_step() -> None:
    total = len(QUESTIONS) + 1  # + tone/generate
    step = st.session_state.step
    progress_bar(step, total)

    if step < len(QUESTIONS):
        q = QUESTIONS[step]
        st.markdown('<div class="morisy-card">', unsafe_allow_html=True)
        st.markdown('<div class="morisy-step">質問</div>', unsafe_allow_html=True)
        st.markdown(f'<div class="morisy-label">{q.label}</div>', unsafe_allow_html=True)
        if q.hint:
            st.markdown(f'<div class="morisy-hint">{q.hint}</div>', unsafe_allow_html=True)

        value = _render_field(q)
        st.markdown("</div>", unsafe_allow_html=True)

        c1, c2, c3 = st.columns([1, 1, 2])
        with c1:
            if st.button("戻る", disabled=step == 0):
                st.session_state.answers[q.key] = value
                st.session_state.step -= 1
                st.rerun()
        with c2:
            if st.button("次へ", type="primary"):
                if not _validate(q, value):
                    st.error("入力してください。")
                else:
                    st.session_state.answers[q.key] = value
                    st.session_state.step += 1
                    st.rerun()
        with c3:
            # 必須4項目が埋まっていれば、詳細をスキップして生成ステップへ
            st.session_state.answers[q.key] = value
            if _required_filled():
                if st.button("入力をスキップして生成へ進む"):
                    st.session_state.step = len(QUESTIONS)
                    st.rerun()
        return

    # ---- 生成ステップ（トーン選択 + APIキー） ----
    st.markdown('<div class="morisy-card">', unsafe_allow_html=True)
    st.markdown('<div class="morisy-label">最終確認 & 生成</div>', unsafe_allow_html=True)
    tone_names = [t.name for t in DEFAULT_TONES]
    idx = st.radio(
        "文体の方向性（任意）",
        range(len(tone_names)),
        format_func=lambda i: tone_names[i],
        index=st.session_state.tone_index,
    )
    st.session_state.tone_index = idx
    st.info(DEFAULT_TONES[idx].description)
    st.markdown("</div>", unsafe_allow_html=True)

    if _preconfigured_key():
        st.caption("OpenAI APIキーは環境変数 / Secrets から読み込みます。")
    else:
        st.text_input(
            "OpenAI APIキー",
            type="password",
            key="openai_api_key",
            help="入力値は画面・ログに表示されません。",
        )

    if not _required_filled():
        st.warning("企業名・職種・地域・URLは必須です。「戻る」から入力してください。")

    c1, c2 = st.columns([1, 1])
    with c1:
        if st.button("戻る"):
            st.session_state.step -= 1
            st.rerun()
    with c2:
        if st.button("求人を生成", type="primary"):
            api_key = _get_api_key()
            if not api_key:
                st.error("OpenAI APIキーを入力してください。")
            elif not _required_filled():
                st.error("企業名・職種・地域・URLを入力してください。")
            else:
                try:
                    _run_generation(api_key)
                    st.rerun()
                except Exception as e:
                    st.error(f"求人生成に失敗しました: {e}")


def _result_step() -> None:
    st.success("Indeed用の求人票を生成しました。内容を確認のうえご利用ください。")

    if st.session_state.get("warnings"):
        with st.container():
            st.warning("確認が必要な注意点があります:")
            for w in st.session_state.warnings:
                st.markdown(f"- {w}")

    st.markdown(st.session_state.generated)

    st.download_button(
        "Markdownをダウンロード",
        data=st.session_state.generated,
        file_name="job_posting.md",
        mime="text/markdown",
    )

    st.markdown("---")
    st.subheader("公開前確認事項")
    unknowns = st.session_state.get("unknowns") or []
    if unknowns:
        st.caption("以下は確証が取れていない項目です。掲載前に企業へ確認してください。")
        for u in unknowns:
            st.markdown(f"- {u}")
    else:
        st.caption("特筆すべき未確認事項は検出されませんでした。最終確認は行ってください。")

    st.subheader("参照情報")
    source_urls = st.session_state.get("source_urls") or []
    if source_urls:
        for u in source_urls:
            st.markdown(f"- {u}")
    else:
        st.caption("外部情報は取得できませんでした（ユーザー入力のみで生成）。")
    errors = st.session_state.get("research_errors") or []
    if errors:
        with st.expander("取得時の警告・エラー"):
            for e in errors:
                st.markdown(f"- {e}")

    # ---- サムネイル生成（β版・デフォルト非表示） ----
    with st.expander("サムネイル生成 β版（品質改善中・任意）"):
        st.caption(
            "現在ベータ版です。日本語テキストは画像生成AIに描画させず、背景生成後にアプリ側で合成します。"
        )
        pre_key = _preconfigured_key()
        if pre_key:
            thumb_key = pre_key
            st.caption("APIキーは環境変数 / Secrets を使用します。")
        else:
            thumb_key = st.text_input(
                "OpenAI APIキー（サムネイル用）", type="password", key="thumb_api_key"
            ).strip()

        feedback = st.text_area(
            "サムネイル追加要望（任意）",
            value="",
            height=80,
            placeholder="例: もっと華やかに、ピンクベージュを強めに、人物の切れを抑えてください",
        )

        c1, c2 = st.columns([1, 1])
        with c1:
            generate = st.button("サムネイルを生成", key="thumb_gen")
        with c2:
            regenerate = st.button("要望を反映して再生成", key="thumb_regen")

        if generate or regenerate:
            if not thumb_key:
                st.error("APIキーを入力してください。")
            else:
                with st.spinner("背景生成→デザイン合成→品質評価中です..."):
                    try:
                        candidates, analysis, copy = generate_thumbnail_candidates(
                            payload=_payload(),
                            final_text=st.session_state.generated,
                            api_key=thumb_key,
                            feedback=feedback if regenerate else "",
                            n=3,
                        )
                        encoded: List[Dict[str, Any]] = []
                        for c in candidates:
                            encoded.append(
                                {
                                    "png_b64": base64.b64encode(c.image_bytes).decode("ascii"),
                                    "score": c.score,
                                    "metrics": c.metrics,
                                }
                            )
                        st.session_state.thumb_candidates = encoded
                        st.session_state.thumb_selected = 0
                        st.success("サムネイル候補を生成しました。")
                        st.caption(f"テンプレート判定: {analysis.get('template_type', 'default')}")
                        st.caption(
                            f"コピー案: {copy.get('main_copy', '')} / {copy.get('sub_copy', '')}"
                        )
                    except Exception as e:
                        st.error(f"サムネイル生成に失敗しました: {e}")

        if st.session_state.thumb_candidates:
            options = [f"候補 {i + 1}" for i in range(len(st.session_state.thumb_candidates))]
            st.session_state.thumb_selected = st.radio(
                "候補を選択",
                options=range(len(options)),
                format_func=lambda i: options[i],
                index=min(st.session_state.thumb_selected, len(options) - 1),
                horizontal=True,
            )

            cols = st.columns(len(st.session_state.thumb_candidates))
            for i, cand in enumerate(st.session_state.thumb_candidates):
                with cols[i]:
                    png = base64.b64decode(cand["png_b64"])
                    st.image(png, caption=f"候補{i+1} / score {cand.get('score', 0)}", use_container_width=True)
                    m = cand.get("metrics", {})
                    st.caption(
                        f"design={m.get('design_quality', '-')}, luxury={m.get('luxury_feminine_feel', '-')}, "
                        f"deco={m.get('decorative_richness', '-')}"
                    )

            selected = st.session_state.thumb_candidates[st.session_state.thumb_selected]
            selected_png = base64.b64decode(selected["png_b64"])
            st.download_button(
                "選択中サムネイルをダウンロード",
                data=BytesIO(selected_png).getvalue(),
                file_name="job_thumbnail.png",
                mime="image/png",
            )

    if st.button("最初から作り直す"):
        st.session_state.step = 0
        st.session_state.answers = {}
        st.session_state.generated = ""
        st.session_state.unknowns = []
        st.session_state.warnings = []
        st.session_state.source_urls = []
        st.session_state.thumb_candidates = []
        st.session_state.thumb_selected = 0
        st.rerun()


def main() -> None:
    st.set_page_config(
        page_title="求人作成エージェント モリシー",
        page_icon="📝",
        layout="wide",
        initial_sidebar_state="collapsed",
    )
    inject_styles()
    _init_state()
    render_header()

    if st.session_state.step > len(QUESTIONS):
        _result_step()
    else:
        _question_step()


if __name__ == "__main__":
    main()
