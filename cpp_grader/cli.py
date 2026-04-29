from __future__ import annotations

import argparse
import sys
from pathlib import Path

from .config import ConfigError, load_assignment_config
from .grader import grade_directory
from .report import write_reports


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="cpp-grader")
    subparsers = parser.add_subparsers(dest="command", required=True)

    grade_parser = subparsers.add_parser("grade", help="grade C++ submissions")
    grade_parser.add_argument("--config", required=True, type=Path, help="assignment JSON config")
    grade_parser.add_argument("--submissions", required=True, type=Path, help="submission directory")
    grade_parser.add_argument("--output", default=Path("reports"), type=Path, help="report output directory")
    grade_parser.add_argument("--no-ai-risk", action="store_true", help="disable AI risk hints")
    grade_parser.add_argument("--no-similarity", action="store_true", help="disable similarity checks")
    grade_parser.add_argument("--no-style", action="store_true", help="disable clang-tidy/cpplint style checks")

    args = parser.parse_args(argv)

    if args.command == "grade":
        return grade(args)

    parser.error(f"Unknown command: {args.command}")
    return 2


def grade(args: argparse.Namespace) -> int:
    try:
        config = load_assignment_config(args.config)
    except (ConfigError, OSError) as exc:
        print(f"Config error: {exc}", file=sys.stderr)
        return 2

    output_dir = args.output.resolve()
    try:
        reports, similarity_matches = grade_directory(
            args.submissions,
            config,
            output_dir,
            ai_risk_enabled=not args.no_ai_risk,
            similarity_enabled=not args.no_similarity,
            style_enabled=not args.no_style,
            progress=lambda student_id, _index, _total: print(f"Grading {student_id}..."),
        )
    except (OSError, RuntimeError) as exc:
        print(f"Submission error: {exc}", file=sys.stderr)
        return 2

    write_reports(
        output_dir=output_dir,
        assignment=config.assignment,
        reports=reports,
        similarity_matches=similarity_matches,
        similarity_threshold=config.similarity_threshold,
    )

    print(f"Done. Reports written to {output_dir}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
