# 开阳本地 CI 门禁（W1）
# 用法: powershell -ExecutionPolicy Bypass -File tools\ci_check.ps1
# 内容: 全量 pytest + 应用导入检查（不启动服务、不写生产库）
$ErrorActionPreference = 'Stop'

$root = Split-Path -Parent $PSScriptRoot
$py = 'C:\Users\16411\AppData\Local\Programs\Python\Python313\python.exe'
if (-not (Test-Path $py)) { $py = 'python' }

$env:PYTHONPATH = Join-Path $root 'src'
Set-Location $root

Write-Host '[ci] 1/2 pytest'
& $py -m pytest tests -q
if ($LASTEXITCODE -ne 0) {
    Write-Host '[ci] FAILED: pytest'
    exit $LASTEXITCODE
}

Write-Host '[ci] 2/2 import app'
& $py -c "import kaiyang.main as m; print('[ci] app import ok, routes =', len(m.app.routes))"
if ($LASTEXITCODE -ne 0) {
    Write-Host '[ci] FAILED: app import'
    exit $LASTEXITCODE
}

Write-Host '[ci] OK'
exit 0
