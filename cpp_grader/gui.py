from __future__ import annotations

import os
import queue
import shutil
import subprocess
import sys
import threading
import time
import traceback
import zipfile
from pathlib import Path
from tkinter import filedialog, messagebox, ttk
import tkinter as tk

from .config import ConfigError, load_assignment_config
from .grader import grade_directory
from .intake import prepare_submissions as prepare_submission_inputs
from .models import StudentReport
from .report import write_reports
from .runner import CPP_SUFFIXES

try:
    from tkinterdnd2 import DND_FILES, TkinterDnD

    DND_AVAILABLE = True
except Exception:
    DND_FILES = ""
    TkinterDnD = None
    DND_AVAILABLE = False


STATUS_CN = {
    "passed": "通过",
    "failed": "未通过",
    "timeout": "超时",
    "runtime_error": "运行错误",
}


def main() -> int:
    root = TkinterDnD.Tk() if DND_AVAILABLE and TkinterDnD else tk.Tk()
    app = GraderApp(root)
    root.mainloop()
    return 0


class GraderApp:
    def __init__(self, root: tk.Tk) -> None:
        self.root = root
        self.root.title("C++ 作业自动批改器")
        self.root.geometry("1120x760")
        self.root.minsize(980, 640)

        self.events: queue.Queue[tuple[str, object]] = queue.Queue()
        self.input_paths: list[Path] = []
        self.report_by_student: dict[str, StudentReport] = {}
        self.current_output_dir: Path | None = None
        self.worker: threading.Thread | None = None
        self.similarity_threshold = 0.75

        self.config_var = tk.StringVar(value=str(Path("examples") / "sum_assignment.json"))
        self.input_var = tk.StringVar(value="")
        self.output_var = tk.StringVar(value=str(default_output_dir()))
        self.status_var = tk.StringVar(value="准备就绪")

        self._build_ui()
        self._poll_events()

    def _build_ui(self) -> None:
        self.root.columnconfigure(0, weight=1)
        self.root.rowconfigure(2, weight=1)

        top = ttk.Frame(self.root, padding=(16, 14, 16, 8))
        top.grid(row=0, column=0, sticky="ew")
        top.columnconfigure(1, weight=1)

        ttk.Label(top, text="作业配置").grid(row=0, column=0, sticky="w", padx=(0, 8), pady=4)
        ttk.Entry(top, textvariable=self.config_var).grid(row=0, column=1, sticky="ew", pady=4)
        ttk.Button(top, text="选择配置", command=self._choose_config).grid(row=0, column=2, padx=(8, 0), pady=4)

        ttk.Label(top, text="提交来源").grid(row=1, column=0, sticky="w", padx=(0, 8), pady=4)
        ttk.Entry(top, textvariable=self.input_var).grid(row=1, column=1, sticky="ew", pady=4)
        input_buttons = ttk.Frame(top)
        input_buttons.grid(row=1, column=2, padx=(8, 0), pady=4)
        ttk.Button(input_buttons, text="选择目录", command=self._choose_submission_dir).grid(row=0, column=0, padx=(0, 6))
        ttk.Button(input_buttons, text="选择文件", command=self._choose_submission_files).grid(row=0, column=1)

        ttk.Label(top, text="输出目录").grid(row=2, column=0, sticky="w", padx=(0, 8), pady=4)
        ttk.Entry(top, textvariable=self.output_var).grid(row=2, column=1, sticky="ew", pady=4)
        ttk.Button(top, text="选择输出", command=self._choose_output_dir).grid(row=2, column=2, padx=(8, 0), pady=4)

        drop_text = "把学生提交目录、zip 压缩包或 .cpp 文件拖到这里"
        if not DND_AVAILABLE:
            drop_text = "当前环境未启用拖拽；打包版可拖拽，也可先用上方按钮选择"

        drop = ttk.Label(
            self.root,
            text=drop_text,
            anchor="center",
            padding=18,
            relief="ridge",
        )
        drop.grid(row=1, column=0, sticky="ew", padx=16, pady=(0, 10))
        if DND_AVAILABLE:
            drop.drop_target_register(DND_FILES)
            drop.dnd_bind("<<Drop>>", self._on_drop)

        main_pane = ttk.PanedWindow(self.root, orient=tk.VERTICAL)
        main_pane.grid(row=2, column=0, sticky="nsew", padx=16, pady=(0, 8))

        table_frame = ttk.Frame(main_pane)
        table_frame.columnconfigure(0, weight=1)
        table_frame.rowconfigure(0, weight=1)
        self.tree = ttk.Treeview(
            table_frame,
            columns=("student", "score", "compile", "tests", "similarity", "risk", "style", "review", "error"),
            show="headings",
            height=12,
        )
        headings = {
            "student": "学生",
            "score": "分数",
            "compile": "编译",
            "tests": "测试",
            "similarity": "最高相似度",
            "risk": "AI 风险",
            "style": "风格",
            "review": "复核",
            "error": "错误",
        }
        widths = {
            "student": 150,
            "score": 90,
            "compile": 70,
            "tests": 90,
            "similarity": 110,
            "risk": 90,
            "style": 80,
            "review": 80,
            "error": 220,
        }
        for column, text in headings.items():
            self.tree.heading(column, text=text)
            self.tree.column(column, width=widths[column], anchor="center" if column != "error" else "w")
        scrollbar = ttk.Scrollbar(table_frame, orient=tk.VERTICAL, command=self.tree.yview)
        self.tree.configure(yscrollcommand=scrollbar.set)
        self.tree.grid(row=0, column=0, sticky="nsew")
        scrollbar.grid(row=0, column=1, sticky="ns")
        self.tree.bind("<<TreeviewSelect>>", self._show_selected_student)
        main_pane.add(table_frame, weight=3)

        detail_frame = ttk.Frame(main_pane)
        detail_frame.columnconfigure(0, weight=1)
        detail_frame.rowconfigure(0, weight=1)
        self.detail = tk.Text(detail_frame, height=10, wrap="word", font=("Microsoft YaHei UI", 10))
        detail_scroll = ttk.Scrollbar(detail_frame, orient=tk.VERTICAL, command=self.detail.yview)
        self.detail.configure(yscrollcommand=detail_scroll.set)
        self.detail.grid(row=0, column=0, sticky="nsew")
        detail_scroll.grid(row=0, column=1, sticky="ns")
        main_pane.add(detail_frame, weight=2)

        bottom = ttk.Frame(self.root, padding=(16, 4, 16, 14))
        bottom.grid(row=3, column=0, sticky="ew")
        bottom.columnconfigure(1, weight=1)

        self.progress = ttk.Progressbar(bottom, mode="indeterminate")
        self.progress.grid(row=0, column=0, sticky="ew", padx=(0, 12))
        ttk.Label(bottom, textvariable=self.status_var).grid(row=0, column=1, sticky="w")
        self.grade_button = ttk.Button(bottom, text="开始批改", command=self._start_grading)
        self.grade_button.grid(row=0, column=2, padx=(8, 0))
        self.open_button = ttk.Button(bottom, text="打开报告文件夹", command=self._open_report_dir, state=tk.DISABLED)
        self.open_button.grid(row=0, column=3, padx=(8, 0))

    def _choose_config(self) -> None:
        path = filedialog.askopenfilename(
            title="选择作业配置 JSON",
            filetypes=[("JSON 配置", "*.json"), ("所有文件", "*.*")],
        )
        if path:
            self.config_var.set(path)

    def _choose_submission_dir(self) -> None:
        path = filedialog.askdirectory(title="选择学生提交目录")
        if path:
            self._set_input_paths([Path(path)])

    def _choose_submission_files(self) -> None:
        paths = filedialog.askopenfilenames(
            title="选择 zip 或 C++ 文件",
            filetypes=[
                ("作业压缩包或 C++ 文件", "*.zip *.cpp *.cc *.cxx *.c++"),
                ("压缩包", "*.zip"),
                ("C++ 源码", "*.cpp *.cc *.cxx *.c++"),
                ("所有文件", "*.*"),
            ],
        )
        if paths:
            self._set_input_paths([Path(path) for path in paths])

    def _choose_output_dir(self) -> None:
        path = filedialog.askdirectory(title="选择报告输出目录")
        if path:
            self.output_var.set(path)

    def _on_drop(self, event) -> None:
        paths = [Path(item) for item in self.root.tk.splitlist(event.data)]
        self._set_input_paths(paths)

    def _set_input_paths(self, paths: list[Path]) -> None:
        self.input_paths = paths
        self.input_var.set("; ".join(str(path) for path in paths))
        self._log(f"已选择 {len(paths)} 个提交来源。")

    def _start_grading(self) -> None:
        if self.worker and self.worker.is_alive():
            messagebox.showinfo("正在批改", "当前批改任务还没有结束。")
            return

        config_path = Path(self.config_var.get()).expanduser()
        output_dir = Path(self.output_var.get()).expanduser()

        if not config_path.exists():
            messagebox.showerror("配置错误", "作业配置文件不存在。")
            return
        if not self.input_paths:
            text = self.input_var.get().strip()
            if text:
                self.input_paths = [Path(text)]
            else:
                messagebox.showerror("缺少提交", "请拖入或选择学生提交目录、zip 或 C++ 文件。")
                return

        self._clear_results()
        self.grade_button.configure(state=tk.DISABLED)
        self.open_button.configure(state=tk.DISABLED)
        self.progress.start(12)
        self.status_var.set("正在批改...")

        paths = list(self.input_paths)
        self.worker = threading.Thread(
            target=self._grade_worker,
            args=(config_path, paths, output_dir),
            daemon=True,
        )
        self.worker.start()

    def _grade_worker(self, config_path: Path, input_paths: list[Path], output_dir: Path) -> None:
        try:
            config = load_assignment_config(config_path)
            self.events.put(("log", f"已读取配置：{config.assignment}"))
            self.events.put(("threshold", config.similarity_threshold))

            submissions_dir = prepare_submission_inputs(input_paths, output_dir)
            self.events.put(("log", f"提交目录：{submissions_dir}"))

            reports, similarity_matches = grade_directory(
                submissions_dir,
                config,
                output_dir,
                progress=lambda student_id, index, total: self.events.put(
                    ("status", f"正在批改 {student_id} ({index}/{total})")
                ),
            )

            for report in reports:
                self.events.put(("student", report))

            write_reports(
                output_dir=output_dir,
                assignment=config.assignment,
                reports=reports,
                similarity_matches=similarity_matches,
                similarity_threshold=config.similarity_threshold,
            )
            self.events.put(("done", {"reports": reports, "output_dir": output_dir, "matches": similarity_matches}))
        except (ConfigError, OSError, RuntimeError, ValueError) as exc:
            self.events.put(("error", f"{exc}"))
        except Exception:
            self.events.put(("error", traceback.format_exc()))

    def _poll_events(self) -> None:
        while True:
            try:
                kind, payload = self.events.get_nowait()
            except queue.Empty:
                break

            if kind == "log":
                self._log(str(payload))
            elif kind == "status":
                self.status_var.set(str(payload))
                self._log(str(payload))
            elif kind == "student":
                self._add_student_row(payload)  # type: ignore[arg-type]
            elif kind == "threshold":
                self.similarity_threshold = float(payload)
            elif kind == "done":
                data = payload  # type: ignore[assignment]
                self.current_output_dir = data["output_dir"]  # type: ignore[index]
                self.progress.stop()
                self.grade_button.configure(state=tk.NORMAL)
                self.open_button.configure(state=tk.NORMAL)
                self.status_var.set(f"批改完成，报告已生成：{self.current_output_dir}")
                self._log("批改完成。已生成 summary.xlsx、summary.csv、report.md、similarity.csv、report.json。")
            elif kind == "error":
                self.progress.stop()
                self.grade_button.configure(state=tk.NORMAL)
                self.status_var.set("批改失败")
                self._log(f"错误：{payload}")
                messagebox.showerror("批改失败", str(payload))

        self.root.after(120, self._poll_events)

    def _add_student_row(self, report: StudentReport) -> None:
        self.report_by_student[report.student_id] = report
        passed = sum(1 for test in report.tests if test.status == "passed")
        total = len(report.tests)
        ai_text = f"{report.ai_risk.score} / {risk_level_cn(report.ai_risk.level)}" if report.ai_risk else ""
        style_text = str(report.style.issue_count) if report.style and report.style.available else "跳过"
        review = "需要复核" if needs_review(report, self.similarity_threshold) else ""
        error = report.error or first_failed_message(report)
        values = (
            report.student_id,
            f"{format_number(report.score)}/{format_number(report.max_score)}",
            "成功" if report.compile_success else "失败",
            f"{passed}/{total}",
            f"{report.max_similarity:.1%}",
            ai_text,
            style_text,
            review,
            error,
        )
        self.tree.insert("", tk.END, iid=report.student_id, values=values)
        self._log(f"{report.student_id}：{values[1]}，编译{values[2]}，AI 风险 {ai_text or '未启用'}，风格 {style_text}。")

    def _show_selected_student(self, _event=None) -> None:
        selection = self.tree.selection()
        if not selection:
            return
        student_id = selection[0]
        report = self.report_by_student.get(student_id)
        if not report:
            return

        lines = [
            f"学生：{report.student_id}",
            f"分数：{format_number(report.score)} / {format_number(report.max_score)}",
            f"编译：{'成功' if report.compile_success else '失败'}",
            f"最高相似度：{report.max_similarity:.1%}",
            "",
            "测试结果：",
        ]

        if report.tests:
            for test in report.tests:
                lines.append(
                    f"- {test.name}：{STATUS_CN.get(test.status, test.status)}，"
                    f"{format_number(test.score)}/{format_number(test.max_score)}，"
                    f"{test.elapsed_seconds:.3f}s"
                )
                if test.message:
                    lines.append(f"  说明：{test.message}")
        else:
            lines.append("- 未运行测试。")

        if report.ai_risk:
            lines.extend(["", f"AI 风险：{report.ai_risk.score} / {risk_level_cn(report.ai_risk.level)}"])
            for flag in report.ai_risk.flags:
                lines.append(f"- {flag}")

        if report.style:
            lines.extend(["", "风格检查：", f"- {report.style.summary}"])
            for issue in report.style.issues[:10]:
                location = f"{issue.path}:{issue.line}" if issue.line else issue.path
                lines.append(f"- {location}：{issue.message}")

        if report.similarity_matches:
            lines.extend(["", "相似度最高的提交："])
            for match in report.similarity_matches:
                other = match.student_b if match.student_a == report.student_id else match.student_a
                lines.append(f"- {other}：{match.score:.1%}")

        if report.error:
            lines.extend(["", f"错误：{report.error}"])
        if report.compile_stderr:
            lines.extend(["", "编译输出：", trim_text(report.compile_stderr, 3000)])

        self._set_detail("\n".join(lines))

    def _open_report_dir(self) -> None:
        if not self.current_output_dir:
            return
        open_in_file_manager(self.current_output_dir)

    def _clear_results(self) -> None:
        self.report_by_student.clear()
        for item in self.tree.get_children():
            self.tree.delete(item)
        self._set_detail("")

    def _log(self, text: str) -> None:
        timestamp = time.strftime("%H:%M:%S")
        self.detail.insert(tk.END, f"[{timestamp}] {text}\n")
        self.detail.see(tk.END)

    def _set_detail(self, text: str) -> None:
        self.detail.delete("1.0", tk.END)
        self.detail.insert("1.0", text)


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


def default_output_dir() -> Path:
    return Path.home() / "cpp-grader-reports"


def needs_review(report: StudentReport, similarity_threshold: float = 0.75) -> bool:
    return bool(
        report.ai_risk and report.ai_risk.score >= 60
        or report.max_similarity >= similarity_threshold
    )


def first_failed_message(report: StudentReport) -> str:
    for test in report.tests:
        if test.status != "passed":
            return STATUS_CN.get(test.status, test.status)
    return ""


def risk_level_cn(level: str) -> str:
    return {"low": "低", "medium": "中", "high": "高"}.get(level, level)


def format_number(value: float) -> str:
    return str(int(value)) if float(value).is_integer() else f"{value:.2f}"


def trim_text(text: str, limit: int) -> str:
    return text if len(text) <= limit else text[:limit] + "\n...（已截断）"


def open_in_file_manager(path: Path) -> None:
    path = path.resolve()
    if sys.platform.startswith("win"):
        os.startfile(path)  # type: ignore[attr-defined]
    elif sys.platform == "darwin":
        subprocess.Popen(["open", str(path)])
    else:
        subprocess.Popen(["xdg-open", str(path)])


if __name__ == "__main__":
    raise SystemExit(main())
