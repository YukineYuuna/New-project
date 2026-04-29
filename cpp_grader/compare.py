from __future__ import annotations


def compare_output(actual: str, expected: str, mode: str, tolerance: float = 1e-6) -> tuple[bool, str]:
    mode = mode.lower()
    if mode == "exact":
        return actual == expected, "exact output mismatch"
    if mode == "trim":
        return actual.strip() == expected.strip(), "trimmed output mismatch"
    if mode == "tokens":
        return actual.split() == expected.split(), "token output mismatch"
    if mode == "lines":
        return _lines(actual) == _lines(expected), "line output mismatch"
    if mode == "float":
        return _compare_float_tokens(actual, expected, tolerance)
    raise ValueError(f"Unknown compare mode: {mode}")


def _lines(text: str) -> list[str]:
    return [line.strip() for line in text.replace("\r\n", "\n").split("\n") if line.strip()]


def _compare_float_tokens(actual: str, expected: str, tolerance: float) -> tuple[bool, str]:
    actual_tokens = actual.split()
    expected_tokens = expected.split()
    if len(actual_tokens) != len(expected_tokens):
        return False, "different number of float tokens"

    for index, (actual_token, expected_token) in enumerate(zip(actual_tokens, expected_tokens), start=1):
        try:
            actual_value = float(actual_token)
            expected_value = float(expected_token)
        except ValueError:
            if actual_token != expected_token:
                return False, f"token {index} differs"
            continue
        if abs(actual_value - expected_value) > tolerance:
            return False, f"float token {index} differs by more than {tolerance}"

    return True, ""
