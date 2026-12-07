# 安装开阳仓库的 Git hooks（W1）
# 用法: powershell -ExecutionPolicy Bypass -File tools\install_git_hooks.ps1
$ErrorActionPreference = 'Stop'
$root = Split-Path -Parent $PSScriptRoot
Set-Location $root
git config core.hooksPath .githooks
$hooks = git config core.hooksPath
Write-Host "[hooks] core.hooksPath = $hooks"
$pre = Join-Path $root '.githooks\pre-push'
Write-Host "[hooks] pre-push exists = $(Test-Path $pre)"
