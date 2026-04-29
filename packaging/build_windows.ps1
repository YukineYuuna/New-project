param(
    [switch]$OneFile
)

$ErrorActionPreference = "Stop"

$python = if ($env:PYTHON) { $env:PYTHON } else { "python" }

& $python -m pip install --upgrade pip
& $python -m pip install -e ".[gui,package]"

$pyinstallerArgs = @(
    "--noconfirm",
    "--clean",
    "--windowed",
    "--name",
    "CPP作业自动批改器",
    "--paths",
    ".",
    "--collect-all",
    "tkinterdnd2"
)

if ($OneFile) {
    $pyinstallerArgs += "--onefile"
}

$pyinstallerArgs += "gui_app.py"

& $python -m PyInstaller @pyinstallerArgs

Write-Host ""
Write-Host "打包完成。请查看 dist 目录。"
