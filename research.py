"""source_url を起点に企業情報を収集するモジュール。

requests + BeautifulSoup で本文を抽出し、同一ドメイン内の
採用・会社概要・アクセス等のページを最大数ページまで追跡する。
取得失敗してもアプリ全体を落とさないよう、例外はすべて errors に集約する。
"""

from __future__ import annotations

import re
from typing import Any, Dict, List, Optional, Set
from urllib import robotparser
from urllib.parse import urljoin, urldefrag, urlparse

import requests

try:
    from bs4 import BeautifulSoup
except Exception:  # pragma: no cover - bs4 未インストール時のフォールバック
    BeautifulSoup = None  # type: ignore


# 採用・会社概要・アクセス系を判定するキーワード（URL/リンク文言の両方に適用）
LINK_KEYWORDS: List[str] = [
    "recruit",
    "career",
    "careers",
    "job",
    "jobs",
    "saiyo",
    "採用",
    "募集",
    "求人",
    "会社概要",
    "企業情報",
    "事業内容",
    "アクセス",
    "about",
    "company",
    "corporate",
    "outline",
    "access",
    "profile",
]

DEFAULT_HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (compatible; MorisyJobAgent/1.0; +https://example.com/bot)"
    ),
    "Accept-Language": "ja,en;q=0.8",
}


def _normalize_url(base: str, href: str) -> Optional[str]:
    if not href:
        return None
    href = href.strip()
    if href.startswith(("mailto:", "tel:", "javascript:", "#")):
        return None
    absolute = urljoin(base, href)
    absolute, _ = urldefrag(absolute)  # フラグメント除去
    parsed = urlparse(absolute)
    if parsed.scheme not in ("http", "https"):
        return None
    return absolute


def _same_domain(a: str, b: str) -> bool:
    ha = urlparse(a).netloc.lower().lstrip("www.")
    hb = urlparse(b).netloc.lower().lstrip("www.")
    return ha == hb


def _looks_relevant(url: str, text: str) -> bool:
    haystack = f"{url} {text}".lower()
    return any(k.lower() in haystack for k in LINK_KEYWORDS)


def _extract_text(html: str) -> str:
    if BeautifulSoup is None:
        # bs4 が無い場合の簡易フォールバック（タグ除去）
        stripped = re.sub(r"(?is)<(script|style|noscript).*?</\1>", " ", html)
        stripped = re.sub(r"(?s)<[^>]+>", " ", stripped)
        return re.sub(r"\s+", " ", stripped).strip()

    soup = BeautifulSoup(html, "html.parser")
    for tag in soup(["script", "style", "noscript", "nav", "footer", "header", "iframe", "svg", "form"]):
        tag.decompose()
    text = soup.get_text("\n")
    lines = [ln.strip() for ln in text.splitlines()]
    lines = [ln for ln in lines if ln]
    return "\n".join(lines)


def _extract_title(html: str) -> str:
    if BeautifulSoup is None:
        m = re.search(r"(?is)<title>(.*?)</title>", html)
        return re.sub(r"\s+", " ", m.group(1)).strip() if m else ""
    soup = BeautifulSoup(html, "html.parser")
    if soup.title and soup.title.string:
        return soup.title.string.strip()
    h1 = soup.find("h1")
    return h1.get_text(strip=True) if h1 else ""


def _extract_links(html: str, base_url: str) -> List[Dict[str, str]]:
    links: List[Dict[str, str]] = []
    if BeautifulSoup is None:
        for m in re.finditer(r'(?is)<a[^>]+href=["\']([^"\']+)["\'][^>]*>(.*?)</a>', html):
            url = _normalize_url(base_url, m.group(1))
            text = re.sub(r"(?s)<[^>]+>", " ", m.group(2))
            if url:
                links.append({"url": url, "text": re.sub(r"\s+", " ", text).strip()})
        return links

    soup = BeautifulSoup(html, "html.parser")
    for a in soup.find_all("a", href=True):
        url = _normalize_url(base_url, a["href"])
        if url:
            links.append({"url": url, "text": a.get_text(" ", strip=True)})
    return links


def _build_robot_parser(start_url: str, timeout: int) -> Optional[robotparser.RobotFileParser]:
    try:
        parsed = urlparse(start_url)
        robots_url = f"{parsed.scheme}://{parsed.netloc}/robots.txt"
        res = requests.get(robots_url, headers=DEFAULT_HEADERS, timeout=timeout)
        if res.status_code >= 400:
            return None
        rp = robotparser.RobotFileParser()
        rp.parse(res.text.splitlines())
        return rp
    except Exception:
        # robots.txt が読めない場合は制限なしとみなす（取得は best-effort）
        return None


def _can_fetch(rp: Optional[robotparser.RobotFileParser], url: str) -> bool:
    if rp is None:
        return True
    try:
        return rp.can_fetch(DEFAULT_HEADERS["User-Agent"], url)
    except Exception:
        return True


def _fetch_html(url: str, timeout: int) -> str:
    res = requests.get(url, headers=DEFAULT_HEADERS, timeout=timeout)
    res.raise_for_status()
    ctype = res.headers.get("Content-Type", "").lower()
    if ctype and "html" not in ctype and "text" not in ctype:
        raise ValueError(f"HTML以外のコンテンツのためスキップ: {ctype}")
    if not res.encoding or res.encoding.lower() == "iso-8859-1":
        res.encoding = res.apparent_encoding or "utf-8"
    return res.text


def gather_company_info(
    source_url: str,
    *,
    max_pages: int = 5,
    timeout: int = 10,
    per_page_chars: int = 3500,
    respect_robots: bool = True,
) -> Dict[str, Any]:
    """source_url を起点に企業情報を収集して返す。

    返却形式::

        {
            "pages": [{"url": str, "title": str, "text": str}, ...],
            "errors": [str, ...],
        }
    """
    result: Dict[str, Any] = {"pages": [], "errors": []}
    source_url = (source_url or "").strip()
    if not source_url:
        return result
    if not source_url.startswith(("http://", "https://")):
        source_url = "https://" + source_url

    rp = _build_robot_parser(source_url, timeout) if respect_robots else None

    visited: Set[str] = set()
    queue: List[str] = [source_url]

    while queue and len(result["pages"]) < max_pages:
        url = queue.pop(0)
        if url in visited:
            continue
        visited.add(url)

        if not _can_fetch(rp, url):
            result["errors"].append(f"robots.txtにより取得をスキップ: {url}")
            continue

        try:
            html = _fetch_html(url, timeout)
        except Exception as e:  # 個別ページの失敗は致命的にしない
            result["errors"].append(f"{url} の取得に失敗: {e}")
            continue

        text = _extract_text(html)
        if len(text) > per_page_chars:
            text = text[:per_page_chars] + "…（以下省略）"

        result["pages"].append(
            {
                "url": url,
                "title": _extract_title(html),
                "text": text,
            }
        )

        # 起点ページからのみ追加リンクを探索（過剰クロール防止）
        if url == source_url:
            try:
                candidates: List[str] = []
                for link in _extract_links(html, url):
                    lurl, ltext = link["url"], link["text"]
                    if not _same_domain(source_url, lurl):
                        continue
                    if lurl in visited or lurl in queue:
                        continue
                    if _looks_relevant(lurl, ltext):
                        candidates.append(lurl)
                # 重複を除いて投入（順序維持）
                seen: Set[str] = set()
                for c in candidates:
                    if c not in seen:
                        seen.add(c)
                        queue.append(c)
            except Exception as e:
                result["errors"].append(f"リンク抽出に失敗: {e}")

    return result


def format_pages_for_prompt(research: Dict[str, Any], max_total_chars: int = 12000) -> str:
    """取得したページ群を、LLMへ渡しやすいプレーンテキストに整形する。"""
    pages = research.get("pages", []) if isinstance(research, dict) else []
    chunks: List[str] = []
    total = 0
    for p in pages:
        block = f"## ページ: {p.get('title') or '(無題)'}\nURL: {p.get('url', '')}\n{p.get('text', '')}\n"
        if total + len(block) > max_total_chars:
            block = block[: max(0, max_total_chars - total)]
            chunks.append(block)
            break
        chunks.append(block)
        total += len(block)
    return "\n".join(chunks).strip()
