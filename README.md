# C++ 作业自动批改器

这是给 C++ 老师用的本地批改工具。最简单的用法是打开网页，上传学生作业压缩包，填几个测试点，然后下载 Excel 成绩表。

它能做：

- 自动编译每个学生的 C++ 代码；
- 自动运行测试点并算分；
- 在网页上显示中文结果；
- 导出 `summary.xlsx` Excel 成绩表；
- 检查同班代码相似度；
- 给出 AI 风险复核提示；
- 有 `clang-tidy` 或 `cpplint` 时自动做代码风格检查。

重要说明：AI 风险只是“需要老师复核”的提示，不是作弊判定。建议结合课堂水平、口头追问、平时作业风格一起判断。

## 最简单用法：打开网页批改

准备：

- 安装 Python 3.10 或更新版本；
- 安装 C++ 编译器，例如 MinGW `g++`；
- 确认在命令行里输入 `g++ --version` 能看到版本信息。

启动：

```powershell
python web_app.py
```

启动后浏览器会自动打开页面。页面里只需要做三件事：

1. 上传学生作业 zip 压缩包；
2. 填测试点：输入、正确输出、分数；
3. 点“开始批改”，下载 Excel。

### 学生压缩包怎么放

如果你已经把全班整理成一个总压缩包，推荐这样放：

```text
submissions.zip
  20260001/
    main.cpp
  20260002/
    main.cpp
```

总压缩包也可以这样放：

```text
submissions.zip
  20260001.cpp
  20260002.cpp
```

如果学生交的是一个人一个 zip，也可以在网页上传处一次多选这些 zip：

```text
20260001.zip
20260002.zip
20260003.zip
```

### 测试点怎么填

测试点就是“给程序输入什么，它应该输出什么”。

例如题目是两数求和：

```text
输入：1 2
正确输出：3
分数：40
```

再加一个测试点：

```text
输入：-5 8
正确输出：3
分数：30
```

分数加起来就是满分。

## 批改后会得到什么

每次批改会生成一个报告文件夹，里面有：

- `summary.xlsx`：Excel 成绩表；
- `summary.csv`：CSV 成绩表；
- `report.md`：中文批改报告；
- `similarity.csv`：代码相似度表；
- `report.json`：给程序二次处理用的完整数据。

## 代码风格检查

工具会自动找：

- `clang-tidy`
- `cpplint`

如果电脑上没有这两个工具，批改仍然能正常完成，只是在报告里显示“已跳过风格检查”。

安装方式可以后面再做，不影响主流程。老师日常先用“编译 + 测试点 + 相似度 + AI 风险提示”就够用。

## 打包成应用程序

打包网页版本：

```powershell
powershell -ExecutionPolicy Bypass -File packaging/build_web_windows.ps1 -OneFile
```

打包后看 `dist` 目录。目标电脑仍然需要能运行 `g++`。

如果还想用桌面窗口版本：

```powershell
python -m pip install -r requirements-gui.txt
python gui_app.py
```

打包桌面窗口版本：

```powershell
powershell -ExecutionPolicy Bypass -File packaging/build_windows.ps1 -OneFile
```

## 高级用法：命令行和 JSON 配置

不想用网页时，可以用命令行：

```powershell
python -m cpp_grader grade --config examples/sum_assignment.json --submissions examples/submissions --output reports
```

JSON 配置只适合后期固定题库、批量重复批改时使用。刚开始不用管它，网页会帮你生成需要的设置。

## 安全提醒

学生代码是不可信代码。当前版本只做超时限制，不是真正的系统沙箱。正式用于大量班级作业时，建议在虚拟机、容器、机房隔离账号或专门评测服务器里运行。
