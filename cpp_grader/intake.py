from __future__ import annotations

import shutil
import time
import zipfile
from pathlib import Path

from .runner import CPP_SUFFIXES


def prepare_submissions(input_paths: list[Path], output_dir: Path) -> Path:
    paths = [path.expanduser().resolve() for path in input_paths]
    missing = [str(path) for path in paths if not path.exists()]
    if missing:
        raise FileNotFoundError(f"提交来源不存在：{'; '.join(missing)}")

    if len(paths) == 1 and paths[0].is_dir():
        return guess_submissions_dir(paths[0])

    import_root = output_dir.resolve() / "_imports" / time.strftime("%Y%m%d_%H%M%S")
    import_root.mkdir(parents=True, exist_ok=True)

    if len(paths) == 1 and paths[0].is_file() and paths[0].suffix.lower() == ".zip":
        extracted = import_root / safe_stem(paths[0])
        extracted.mkdir(parents=True, exist_ok=True)
        safe_extract_zip(paths[0], extracted)
        return guess_submissions_dir(extracted)

    for path in paths:
        if path.is_dir():
            target = unique_path(import_root / path.name)
            shutil.copytree(path, target)
        elif path.suffix.lower() == ".zip":
            target = unique_path(import_root / safe_stem(path))
            target.mkdir(parents=True, exist_ok=True)
            safe_extract_zip(path, target)
        elif path.suffix.lower() in CPP_SUFFIXES:
            shutil.copy2(path, unique_path(import_root / path.name))
        else:
            raise ValueError(f"不支持的提交文件类型：{path.name}")

    return guess_submissions_dir(import_root)


def guess_submissions_dir(root: Path, depth: int = 0) -> Path:
    direct_count = count_direct_submissions(root)
    if direct_count >= 2:
        return root

    named_candidates = ["submissions", "submission", "作业", "提交", "代码"]
    for name in named_candidates:
        candidate = root / name
        if candidate.is_dir() and count_direct_submissions(candidate) > direct_count:
            return guess_submissions_dir(candidate, depth + 1)

    visible_dirs = [
        child for child in root.iterdir()
        if child.is_dir() and not child.name.startswith(".") and child.name != "__MACOSX"
    ]
    if depth < 4 and direct_count <= 1 and len(visible_dirs) == 1:
        return guess_submissions_dir(visible_dirs[0], depth + 1)

    return root


def count_direct_submissions(root: Path) -> int:
    count = 0
    for child in root.iterdir():
        if child.is_file() and child.suffix.lower() in CPP_SUFFIXES:
            count += 1
        elif child.is_dir() and any(path.suffix.lower() in CPP_SUFFIXES for path in child.rglob("*")):
            count += 1
    return count


def safe_extract_zip(zip_path: Path, target: Path) -> None:
    target = target.resolve()
    with zipfile.ZipFile(zip_path) as archive:
        for member in archive.infolist():
            member_path = (target / member.filename).resolve()
            if not member_path.is_relative_to(target):
                raise ValueError(f"压缩包包含不安全路径：{member.filename}")
        archive.extractall(target)


def unique_path(path: Path) -> Path:
    if not path.exists():
        return path
    stem = path.stem
    suffix = path.suffix
    parent = path.parent
    for index in range(2, 1000):
        candidate = parent / f"{stem}_{index}{suffix}"
        if not candidate.exists():
            return candidate
    raise FileExistsError(f"无法生成不重复路径：{path}")


def safe_stem(path: Path) -> str:
    return "".join(char if char.isalnum() or char in ("-", "_") else "_" for char in path.stem) or "submission"
