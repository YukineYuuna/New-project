from __future__ import annotations

import argparse
import html
import mimetypes
import socket
import time
import urllib.parse
import webbrowser
from dataclasses import dataclass
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

from .config import DEFAULT_COMPILE_ARGS
from .grader import grade_directory
from .intake import prepare_submissions, safe_stem, unique_path
from .models import AssignmentConfig, StudentReport, TestCase
from .report import write_reports


APP_TITLE = "C++ 作业批改"
DEFAULT_OUTPUT_ROOT = Path("web_reports")


@dataclass
class UploadedFile:
    filename: str
    content: bytes


@dataclass
class MultipartData:
    fields: dict[str, list[str]]
    files: dict[str, list[UploadedFile]]

    def first(self, name: str, default: str = "") -> str:
        values = self.fields.get(name)
        return values[0] if values else default

    def files_for(self, name: str) -> list[UploadedFile]:
        return self.files.get(name, [])


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="cpp-grader-web")
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", default=8765, type=int)
    parser.add_argument("--output-root", default=DEFAULT_OUTPUT_ROOT, type=Path)
    parser.add_argument("--no-browser", action="store_true")
    args = parser.parse_args(argv)

    port = find_available_port(args.host, args.port)
    server = GraderWebServer((args.host, port), GraderRequestHandler, args.output_root.resolve())
    url = f"http://{args.host}:{port}/"
    print(f"{APP_TITLE} 已启动：{url}")
    if not args.no_browser:
        webbrowser.open(url)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\n已停止。")
    finally:
        server.server_close()
    return 0


class GraderWebServer(ThreadingHTTPServer):
    def __init__(self, server_address, request_handler_class, output_root: Path):
        super().__init__(server_address, request_handler_class)
        self.output_root = output_root
        self.output_root.mkdir(parents=True, exist_ok=True)


class GraderRequestHandler(BaseHTTPRequestHandler):
    server: GraderWebServer

    def do_GET(self) -> None:
        parsed = urllib.parse.urlparse(self.path)
        if parsed.path == "/":
            self.send_html(index_page())
            return
        if parsed.path.startswith("/download/"):
            self._download(parsed.path)
            return
        self.send_error(404, "未找到页面")

    def do_POST(self) -> None:
        parsed = urllib.parse.urlparse(self.path)
        if parsed.path != "/grade":
            self.send_error(404, "未找到页面")
            return
        try:
            data = parse_multipart(self)
            result_html = handle_grade_request(data, self.server.output_root)
            self.send_html(result_html)
        except Exception as exc:
            self.send_html(error_page(str(exc)), status=400)

    def send_html(self, body: str, status: int = 200) -> None:
        encoded = body.encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        self.send_header("Content-Length", str(len(encoded)))
        self.end_headers()
        self.wfile.write(encoded)

    def _download(self, path: str) -> None:
        parts = [urllib.parse.unquote(part) for part in path.split("/") if part]
        if len(parts) != 3:
            self.send_error(404, "下载路径不正确")
            return
        _download, job_id, filename = parts
        if not is_safe_name(job_id) or not is_safe_name(filename):
            self.send_error(403, "下载路径不安全")
            return
        file_path = (self.server.output_root / job_id / filename).resolve()
        job_root = (self.server.output_root / job_id).resolve()
        if not file_path.is_relative_to(job_root) or not file_path.exists():
            self.send_error(404, "文件不存在")
            return
        content = file_path.read_bytes()
        content_type = mimetypes.guess_type(file_path.name)[0] or "application/octet-stream"
        self.send_response(200)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(content)))
        self.send_header("Content-Disposition", f'attachment; filename="{file_path.name}"')
        self.end_headers()
        self.wfile.write(content)

    def log_message(self, format: str, *args) -> None:
        print(f"[{time.strftime('%H:%M:%S')}] {format % args}")


def handle_grade_request(data: MultipartData, output_root: Path) -> str:
    uploads = [upload for upload in data.files_for("students_zip") if upload.content]
    if not uploads:
        raise ValueError("请上传学生作业 zip 压缩包。")
    bad_files = [upload.filename for upload in uploads if not upload.filename.lower().endswith(".zip")]
    if bad_files:
        raise ValueError(f"目前网页上传只接收 .zip 压缩包：{', '.join(bad_files)}")

    config = config_from_form(data)
    name_part = "multi_zip" if len(uploads) > 1 else safe_stem(Path(uploads[0].filename))
    job_id = time.strftime("%Y%m%d_%H%M%S") + "_" + name_part
    output_dir = output_root / job_id
    output_dir.mkdir(parents=True, exist_ok=True)

    upload_dir = output_dir / "uploads"
    upload_dir.mkdir(parents=True, exist_ok=True)
    upload_paths: list[Path] = []
    for upload in uploads:
        upload_path = unique_path(upload_dir / Path(upload.filename).name)
        upload_path.write_bytes(upload.content)
        upload_paths.append(upload_path)

    submissions_dir = prepare_submissions(upload_paths, output_dir)

    reports, matches = grade_directory(submissions_dir, config, output_dir)
    write_reports(output_dir, config.assignment, reports, matches, config.similarity_threshold)
    return result_page(job_id, config.assignment, reports, output_dir)


def config_from_form(data: MultipartData) -> AssignmentConfig:
    assignment = data.first("assignment", "C++ 作业").strip() or "C++ 作业"
    compiler = data.first("compiler", "g++").strip() or "g++"
    time_limit = parse_float(data.first("time_limit", "2"), 2.0)
    course_level = data.first("course_level", "beginner")
    style_enabled = data.first("style_enabled") == "on"

    test_names = data.fields.get("test_name", [])
    inputs = data.fields.get("test_input", [])
    expecteds = data.fields.get("test_expected", [])
    points = data.fields.get("test_points", [])

    tests: list[TestCase] = []
    count = max(len(inputs), len(expecteds), len(points), 1)
    for index in range(count):
        input_text = value_at(inputs, index).replace("\r\n", "\n")
        expected_text = value_at(expecteds, index).replace("\r\n", "\n")
        point_value = parse_float(value_at(points, index), 10.0)
        if not expected_text.strip():
            continue
        tests.append(
            TestCase(
                name=value_at(test_names, index) or f"测试点 {index + 1}",
                input_text=input_text,
                expected_text=expected_text,
                points=point_value,
                compare="trim",
            )
        )

    if not tests:
        raise ValueError("至少填写一个测试点，并填写正确输出。")

    return AssignmentConfig(
        assignment=assignment,
        compiler=compiler,
        compile_args=DEFAULT_COMPILE_ARGS,
        tests=tests,
        time_limit_seconds=time_limit,
        compile_timeout_seconds=20.0,
        similarity_enabled=True,
        similarity_k_gram=8,
        similarity_threshold=0.75,
        ai_risk_enabled=True,
        course_level=course_level,
        style_enabled=style_enabled,
        style_tool="auto",
        style_timeout_seconds=10.0,
    )


def parse_multipart(handler: BaseHTTPRequestHandler) -> MultipartData:
    content_type = handler.headers.get("Content-Type", "")
    marker = "boundary="
    if marker not in content_type:
        raise ValueError("请求格式错误：缺少 multipart boundary。")
    boundary = content_type.split(marker, 1)[1].strip().strip('"')
    length = int(handler.headers.get("Content-Length", "0"))
    body = handler.rfile.read(length)
    delimiter = b"--" + boundary.encode("utf-8")

    fields: dict[str, list[str]] = {}
    files: dict[str, list[UploadedFile]] = {}

    for part in body.split(delimiter):
        part = part.strip()
        if not part or part == b"--":
            continue
        if part.endswith(b"--"):
            part = part[:-2].strip()
        if b"\r\n\r\n" not in part:
            continue
        raw_headers, content = part.split(b"\r\n\r\n", 1)
        if content.endswith(b"\r\n"):
            content = content[:-2]
        headers = parse_part_headers(raw_headers.decode("utf-8", errors="ignore"))
        disposition = headers.get("content-disposition", "")
        params = parse_disposition_params(disposition)
        name = params.get("name")
        if not name:
            continue
        filename = params.get("filename")
        if filename:
            files.setdefault(name, []).append(UploadedFile(filename=Path(filename).name, content=content))
        else:
            fields.setdefault(name, []).append(content.decode("utf-8", errors="replace"))

    return MultipartData(fields=fields, files=files)


def parse_part_headers(raw_headers: str) -> dict[str, str]:
    headers: dict[str, str] = {}
    for line in raw_headers.splitlines():
        if ":" not in line:
            continue
        name, value = line.split(":", 1)
        headers[name.lower().strip()] = value.strip()
    return headers


def parse_disposition_params(disposition: str) -> dict[str, str]:
    params: dict[str, str] = {}
    for part in disposition.split(";"):
        part = part.strip()
        if "=" not in part:
            continue
        name, value = part.split("=", 1)
        params[name.strip()] = value.strip().strip('"')
    return params


def index_page() -> str:
    return page_shell(
        f"""
        <form class="panel" action="/grade" method="post" enctype="multipart/form-data">
          <section class="band">
            <h2>1. 上传学生作业</h2>
            <input class="file" type="file" name="students_zip" accept=".zip" multiple required>
            <p class="hint">可以上传一个“全班总 zip”，也可以一次多选“每个学生一个 zip”。</p>
          </section>

          <section class="grid">
            <label>题目名称
              <input name="assignment" value="两数求和">
            </label>
            <label>编译器
              <input name="compiler" value="g++">
            </label>
            <label>运行限时（秒）
              <input name="time_limit" type="number" value="2" min="1" step="0.5">
            </label>
            <label>课程阶段
              <select name="course_level">
                <option value="beginner">初学</option>
                <option value="intermediate">进阶</option>
              </select>
            </label>
          </section>

          <section class="band">
            <div class="section-title">
              <h2>2. 填测试点</h2>
              <button type="button" onclick="addTest()">添加测试点</button>
            </div>
            <div id="tests">
              {test_row(1, "1 2", "3", "40")}
              {test_row(2, "-5 8", "3", "30")}
              {test_row(3, "100000 200000", "300000", "30")}
            </div>
          </section>

          <section class="options">
            <label class="check"><input type="checkbox" name="style_enabled" checked> 检查代码风格（有 clang-tidy 或 cpplint 时自动使用）</label>
          </section>

          <div class="actions">
            <button class="primary" type="submit">开始批改</button>
          </div>
        </form>
        <script>
          let testIndex = 4;
          function addTest() {{
            const wrapper = document.createElement('div');
            wrapper.innerHTML = `{test_row_js()}`;
            document.getElementById('tests').appendChild(wrapper.firstElementChild);
            testIndex += 1;
          }}
          function removeTest(button) {{
            const rows = document.querySelectorAll('.test-row');
            if (rows.length > 1) button.closest('.test-row').remove();
          }}
        </script>
        """
    )


def test_row(index: int, input_text: str = "", expected: str = "", points: str = "10") -> str:
    return f"""
    <div class="test-row">
      <div class="test-head">
        <strong>测试点 {index}</strong>
        <button type="button" onclick="removeTest(this)">删除</button>
      </div>
      <input name="test_name" value="测试点 {index}" hidden>
      <label>输入
        <textarea name="test_input" rows="3">{_html(input_text)}</textarea>
      </label>
      <label>正确输出
        <textarea name="test_expected" rows="3">{_html(expected)}</textarea>
      </label>
      <label>分数
        <input name="test_points" type="number" min="0" step="1" value="{_html(points)}">
      </label>
    </div>
    """


def test_row_js() -> str:
    return """
    <div class="test-row">
      <div class="test-head">
        <strong>测试点 ${testIndex}</strong>
        <button type="button" onclick="removeTest(this)">删除</button>
      </div>
      <input name="test_name" value="测试点 ${testIndex}" hidden>
      <label>输入
        <textarea name="test_input" rows="3"></textarea>
      </label>
      <label>正确输出
        <textarea name="test_expected" rows="3"></textarea>
      </label>
      <label>分数
        <input name="test_points" type="number" min="0" step="1" value="10">
      </label>
    </div>
    """.replace("\n", "").replace("`", "\\`")


def result_page(job_id: str, assignment: str, reports: list[StudentReport], output_dir: Path) -> str:
    rows = "\n".join(result_row(report) for report in sorted(reports, key=lambda item: item.student_id.lower()))
    return page_shell(
        f"""
        <div class="panel">
          <div class="result-head">
            <div>
              <h2>{_html(assignment)} 批改完成</h2>
              <p>{_html(str(output_dir))}</p>
            </div>
            <div class="downloads">
              <a class="primary link-button" href="/download/{_url(job_id)}/summary.xlsx">下载 Excel</a>
              <a class="link-button" href="/download/{_url(job_id)}/summary.csv">下载 CSV</a>
              <a class="link-button" href="/download/{_url(job_id)}/report.md">下载 Markdown</a>
            </div>
          </div>
          <table>
            <thead>
              <tr>
                <th>学生</th><th>分数</th><th>编译</th><th>测试</th><th>最高相似度</th><th>AI风险</th><th>风格</th><th>复核</th>
              </tr>
            </thead>
            <tbody>{rows}</tbody>
          </table>
          <div class="actions"><a class="link-button" href="/">继续批改下一次作业</a></div>
        </div>
        """
    )


def result_row(report: StudentReport) -> str:
    passed = sum(1 for test in report.tests if test.status == "passed")
    total = len(report.tests)
    ai = f"{report.ai_risk.score} / {risk_level_cn(report.ai_risk.level)}" if report.ai_risk else ""
    style = report.style.issue_count if report.style and report.style.available else "跳过"
    review = "需要复核" if (report.ai_risk and report.ai_risk.score >= 60) or report.max_similarity >= 0.75 else ""
    return f"""
      <tr>
        <td>{_html(report.student_id)}</td>
        <td>{format_number(report.score)} / {format_number(report.max_score)}</td>
        <td>{'成功' if report.compile_success else '失败'}</td>
        <td>{passed} / {total}</td>
        <td>{report.max_similarity:.1%}</td>
        <td>{_html(ai)}</td>
        <td>{_html(str(style))}</td>
        <td>{review}</td>
      </tr>
    """


def error_page(message: str) -> str:
    return page_shell(
        f"""
        <div class="panel error">
          <h2>批改失败</h2>
          <p>{_html(message)}</p>
          <a class="link-button" href="/">返回重新填写</a>
        </div>
        """
    )


def page_shell(content: str) -> str:
    return f"""<!doctype html>
<html lang="zh-CN">
<head>
  <meta charset="utf-8">
  <meta name="viewport" content="width=device-width, initial-scale=1">
  <title>{APP_TITLE}</title>
  <style>
    :root {{
      color-scheme: light;
      font-family: "Microsoft YaHei UI", "Segoe UI", sans-serif;
      background: #f6f7f9;
      color: #1f2937;
    }}
    * {{ box-sizing: border-box; }}
    body {{ margin: 0; }}
    header {{
      background: #14532d;
      color: white;
      padding: 18px 28px;
    }}
    h1 {{ margin: 0; font-size: 24px; font-weight: 700; }}
    h2 {{ margin: 0 0 14px; font-size: 18px; }}
    main {{ max-width: 1160px; margin: 24px auto 48px; padding: 0 18px; }}
    .panel {{
      background: white;
      border: 1px solid #dde3ea;
      border-radius: 8px;
      padding: 20px;
      box-shadow: 0 10px 28px rgba(31, 41, 55, 0.08);
    }}
    .band {{ border-top: 1px solid #e5e7eb; padding-top: 18px; margin-top: 18px; }}
    .band:first-child {{ border-top: 0; padding-top: 0; margin-top: 0; }}
    .grid {{ display: grid; grid-template-columns: repeat(4, minmax(0, 1fr)); gap: 14px; margin-top: 18px; }}
    label {{ display: grid; gap: 6px; font-weight: 600; color: #374151; }}
    input, select, textarea {{
      width: 100%;
      border: 1px solid #cbd5e1;
      border-radius: 6px;
      padding: 9px 10px;
      font: inherit;
      background: white;
    }}
    textarea {{ resize: vertical; min-height: 74px; font-family: Consolas, "Microsoft YaHei UI", monospace; }}
    .file {{ padding: 14px; background: #f8fafc; }}
    .hint {{ margin: 8px 0 0; color: #64748b; }}
    .section-title, .test-head, .result-head, .downloads, .actions {{
      display: flex;
      align-items: center;
      justify-content: space-between;
      gap: 12px;
    }}
    .test-row {{
      display: grid;
      grid-template-columns: 1fr 1fr 120px;
      gap: 12px;
      border: 1px solid #e5e7eb;
      border-radius: 8px;
      padding: 14px;
      margin-top: 12px;
    }}
    .test-head {{ grid-column: 1 / -1; }}
    .options {{ margin-top: 18px; }}
    .check {{ display: flex; align-items: center; gap: 8px; font-weight: 600; }}
    .check input {{ width: auto; }}
    button, .link-button {{
      border: 1px solid #cbd5e1;
      background: #fff;
      border-radius: 6px;
      padding: 9px 14px;
      color: #1f2937;
      text-decoration: none;
      font: inherit;
      cursor: pointer;
      white-space: nowrap;
    }}
    .primary {{ background: #166534; border-color: #166534; color: white; }}
    .actions {{ justify-content: flex-end; margin-top: 20px; }}
    table {{ width: 100%; border-collapse: collapse; margin-top: 18px; }}
    th, td {{ padding: 10px 12px; border-bottom: 1px solid #e5e7eb; text-align: left; }}
    th {{ background: #f8fafc; color: #374151; }}
    .result-head p {{ margin: 4px 0 0; color: #6b7280; }}
    .error {{ border-color: #fecaca; background: #fff7f7; }}
    @media (max-width: 820px) {{
      .grid, .test-row {{ grid-template-columns: 1fr; }}
      .result-head, .downloads {{ align-items: stretch; flex-direction: column; }}
      table {{ font-size: 14px; }}
    }}
  </style>
</head>
<body>
  <header><h1>{APP_TITLE}</h1></header>
  <main>{content}</main>
</body>
</html>"""


def find_available_port(host: str, preferred_port: int) -> int:
    for port in range(preferred_port, preferred_port + 50):
        with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
            try:
                sock.bind((host, port))
            except OSError:
                continue
            return port
    raise OSError("没有找到可用端口。")


def value_at(values: list[str], index: int, default: str = "") -> str:
    return values[index] if index < len(values) else default


def parse_float(value: str, default: float) -> float:
    try:
        return float(value)
    except (TypeError, ValueError):
        return default


def is_safe_name(value: str) -> bool:
    return bool(value) and all(char.isalnum() or char in "._-" for char in value)


def risk_level_cn(level: str) -> str:
    return {"low": "低", "medium": "中", "high": "高"}.get(level, level)


def format_number(value: float) -> str:
    return str(int(value)) if float(value).is_integer() else f"{value:.2f}"


def _html(value: str) -> str:
    return html.escape(value, quote=True)


def _url(value: str) -> str:
    return urllib.parse.quote(value)


if __name__ == "__main__":
    raise SystemExit(main())
