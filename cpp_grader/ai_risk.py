from __future__ import annotations

import re

from .models import AiRiskReport
from .similarity import strip_comments_and_literals


GENERIC_COMMENT_PATTERNS = [
    r"\bthis program\b",
    r"\btime complexity\b",
    r"\bspace complexity\b",
    r"\bedge cases?\b",
    r"\bhelper function\b",
    r"\binitialize\b",
    r"\bprocess the input\b",
    r"\breturn the result\b",
]

BEGINNER_ADVANCED_PATTERNS = [
    r"\blambda\b",
    r"\bauto\b",
    r"\btemplate\s*<",
    r"\bconstexpr\b",
    r"\bdecltype\b",
    r"\bunordered_map\b",
    r"\bpriority_queue\b",
    r"\bsetprecision\b",
    r"\bregex\b",
    r"\branges::",
]


def assess_ai_risk(
    code: str,
    max_similarity: float = 0.0,
    course_level: str = "beginner",
    similarity_threshold: float = 0.75,
) -> AiRiskReport:
    flags: list[str] = []
    score = 0

    if max_similarity >= similarity_threshold:
        points = 40 if max_similarity >= 0.9 else 30
        score += points
        flags.append(f"代码与同班其他提交相似度较高：{max_similarity:.1%}")

    comment_ratio = _comment_ratio(code)
    if comment_ratio >= 0.25:
        score += 10
        flags.append(f"注释占比较高：{comment_ratio:.1%}")

    generic_comment_count = _count_patterns(code.lower(), GENERIC_COMMENT_PATTERNS)
    if generic_comment_count >= 2:
        score += min(20, 6 * generic_comment_count)
        flags.append(f"出现多处模板化解释性注释：{generic_comment_count} 处")

    cleaned = strip_comments_and_literals(code)
    if course_level.lower() == "beginner":
        advanced_count = _count_patterns(cleaned, BEGINNER_ADVANCED_PATTERNS)
        if advanced_count >= 3:
            score += min(20, advanced_count * 4)
            flags.append(f"初学阶段代码中出现较多高级语法或库特征：{advanced_count} 处")

    long_identifier_count = len(re.findall(r"\b[a-z][A-Za-z0-9]{18,}\b", cleaned))
    if long_identifier_count >= 4:
        score += 8
        flags.append(f"长描述性变量/函数名较多：{long_identifier_count} 个")

    if not flags:
        flags.append("未发现明显自动化风险信号")

    score = max(0, min(100, score))
    return AiRiskReport(score=score, level=_level(score), flags=flags)


def _comment_ratio(code: str) -> float:
    comment_chars = 0
    total = max(1, len(code))

    for match in re.finditer(r"//.*?$|/\*.*?\*/", code, flags=re.DOTALL | re.MULTILINE):
        comment_chars += len(match.group(0))

    return comment_chars / total


def _count_patterns(text: str, patterns: list[str]) -> int:
    return sum(len(re.findall(pattern, text, flags=re.IGNORECASE)) for pattern in patterns)


def _level(score: int) -> str:
    if score >= 70:
        return "high"
    if score >= 40:
        return "medium"
    return "low"
