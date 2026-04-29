from __future__ import annotations

import re
from collections.abc import Iterable

from .models import SimilarityMatch


CPP_KEYWORDS = {
    "alignas", "alignof", "and", "and_eq", "asm", "auto", "bitand", "bitor",
    "bool", "break", "case", "catch", "char", "char16_t", "char32_t", "class",
    "compl", "const", "constexpr", "const_cast", "continue", "decltype", "default",
    "delete", "do", "double", "dynamic_cast", "else", "enum", "explicit", "export",
    "extern", "false", "float", "for", "friend", "goto", "if", "inline", "int",
    "long", "mutable", "namespace", "new", "noexcept", "not", "not_eq", "nullptr",
    "operator", "or", "or_eq", "private", "protected", "public", "register",
    "reinterpret_cast", "return", "short", "signed", "sizeof", "static",
    "static_assert", "static_cast", "struct", "switch", "template", "this",
    "thread_local", "throw", "true", "try", "typedef", "typeid", "typename",
    "union", "unsigned", "using", "virtual", "void", "volatile", "wchar_t",
    "while", "xor", "xor_eq",
}

TOKEN_RE = re.compile(
    r"[A-Za-z_]\w*|\d+(?:\.\d+)?|==|!=|<=|>=|&&|\|\||<<|>>|\+\+|--|->|::|"
    r"[-+*/%<>=!&|^~?:;,.(){}\[\]]"
)


def compare_all_submissions(
    code_by_student: dict[str, str],
    k_gram: int = 8,
) -> list[SimilarityMatch]:
    fingerprints = {
        student_id: fingerprint_code(code, k_gram)
        for student_id, code in code_by_student.items()
    }

    matches: list[SimilarityMatch] = []
    student_ids = sorted(code_by_student)
    for left_index, student_a in enumerate(student_ids):
        for student_b in student_ids[left_index + 1:]:
            left = fingerprints[student_a]
            right = fingerprints[student_b]
            score = fingerprint_similarity(left, right)
            matches.append(
                SimilarityMatch(
                    student_a=student_a,
                    student_b=student_b,
                    score=score,
                    shared_fingerprints=len(left & right),
                )
            )

    return sorted(matches, key=lambda match: match.score, reverse=True)


def fingerprint_code(code: str, k_gram: int = 8) -> set[int]:
    tokens = tokenize_cpp(code)
    if not tokens:
        return set()
    if len(tokens) < k_gram:
        return {hash(tuple(tokens))}
    return {hash(tuple(tokens[index:index + k_gram])) for index in range(len(tokens) - k_gram + 1)}


def fingerprint_similarity(left: set[int], right: set[int]) -> float:
    if not left and not right:
        return 0.0
    if not left or not right:
        return 0.0
    return (2.0 * len(left & right)) / (len(left) + len(right))


def tokenize_cpp(code: str) -> list[str]:
    cleaned = strip_comments_and_literals(code)
    tokens: list[str] = []
    for token in TOKEN_RE.findall(cleaned):
        if token in {"STR", "CHAR"}:
            tokens.append(token)
        elif _is_number(token):
            tokens.append("NUM")
        elif _is_identifier(token):
            tokens.append(token if token in CPP_KEYWORDS else "ID")
        else:
            tokens.append(token)
    return tokens


def strip_comments_and_literals(code: str) -> str:
    result: list[str] = []
    index = 0
    length = len(code)

    while index < length:
        char = code[index]
        next_char = code[index + 1] if index + 1 < length else ""

        if char == "/" and next_char == "/":
            index += 2
            while index < length and code[index] not in "\r\n":
                index += 1
            result.append("\n")
            continue

        if char == "/" and next_char == "*":
            index += 2
            while index + 1 < length and not (code[index] == "*" and code[index + 1] == "/"):
                result.append("\n" if code[index] in "\r\n" else " ")
                index += 1
            index += 2
            continue

        if char == '"':
            index = _consume_quoted(code, index, '"')
            result.append(" STR ")
            continue

        if char == "'":
            index = _consume_quoted(code, index, "'")
            result.append(" CHAR ")
            continue

        result.append(char)
        index += 1

    return "".join(result)


def top_matches_for_student(
    student_id: str,
    matches: Iterable[SimilarityMatch],
    limit: int = 3,
) -> list[SimilarityMatch]:
    related = [
        match for match in matches
        if match.student_a == student_id or match.student_b == student_id
    ]
    return sorted(related, key=lambda match: match.score, reverse=True)[:limit]


def max_similarity_for_student(student_id: str, matches: Iterable[SimilarityMatch]) -> float:
    top = top_matches_for_student(student_id, matches, limit=1)
    return top[0].score if top else 0.0


def _consume_quoted(code: str, start: int, quote: str) -> int:
    index = start + 1
    while index < len(code):
        if code[index] == "\\":
            index += 2
            continue
        if code[index] == quote:
            return index + 1
        index += 1
    return index


def _is_number(token: str) -> bool:
    return token[0].isdigit()


def _is_identifier(token: str) -> bool:
    return bool(re.match(r"^[A-Za-z_]\w*$", token))
