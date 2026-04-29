param(
    [switch]$OneFile
)

$ErrorActionPreference = "Stop"

$python = if ($env:PYTHON) { $env:PYTHON } else { "python" }

& $python -m pip install --upgrade pip
& $python -m pip install pyinstaller

$pyinstallerArgs = @(
    "--noconfirm",
    "--clean",
    "--name",
    "CPP作业批改网页",
    "--paths",
    "."
)

if ($OneFile) {
    $pyinstallerArgs += "--onefile"
}

$pyinstallerArgs += "web_app.py"

& $python -m PyInstaller @pyinstallerArgs

Write-Host ""
Write-Host "打包完成。请查看 dist 目录。"
