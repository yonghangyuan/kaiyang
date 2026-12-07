# 开阳服务守护 — 已监听则退出, 否则隐藏启动 uvicorn。
# 计划任务 KaiyangServer 每天 06:50 调用（也可手动: powershell -File tools\kaiyang_server.ps1）
$ErrorActionPreference = 'SilentlyContinue'

$py   = 'C:\Users\16411\AppData\Local\Programs\Python\Python313\python.exe'
$root = 'F:\kaiyang'
$port = 8721

if (-not (Test-Path $py)) { Write-Output "python not found: $py"; exit 1 }

$now = Get-Date
$todayBrief = 'F:\kaiyang\reports\briefs\' + $now.ToString('yyyy-MM-dd') + '.md'
# 2026-12-08: 登录补跑时先异步补简报/云端简报，不再等 uvicorn 启动
# （此前补跑进程偶发被杀，导致整天没有简报；今日 07:27 登录未能补出即此原因）
$briefSpawned = $false
if (-not $briefSpawned -and $now.Hour -ge 7 -and -not (Test-Path $todayBrief)) {
  Start-Process -FilePath 'powershell.exe' -ArgumentList '-NoProfile','-ExecutionPolicy','Bypass','-File',"$root\tools\kaiyang_brief.ps1" -WindowStyle Hidden
  $briefSpawned = $true
  Write-Output "today brief missing -> spawned catch-up"
}
$cloudBrief = "$root\reports\briefs\cloud\latest.md"
if ($now.Hour -ge 7 -and (-not (Test-Path $cloudBrief) -or (Get-Item $cloudBrief).LastWriteTime.Date -lt $now.Date)) {
  Start-Process -FilePath 'powershell.exe' -ArgumentList '-NoProfile','-ExecutionPolicy','Bypass','-File',"$root\tools\cloud_brief_pull.ps1" -WindowStyle Hidden
  Write-Output "cloud brief stale -> spawned pull"
}
$listening = Get-NetTCPConnection -LocalPort $port -State Listen -ErrorAction SilentlyContinue

if ($listening) {
  Write-Output "kaiyang already listening on $port"
} else {
  New-Item -ItemType Directory -Force -Path "$root\reports" | Out-Null
  $env:PYTHONIOENCODING = 'utf-8'

  Start-Process -FilePath $py `
    -ArgumentList @('-u', '-m', 'uvicorn', 'kaiyang.main:app', '--host', '127.0.0.1', '--port', "$port", '--log-level', 'warning') `
    -WorkingDirectory $root `
    -WindowStyle Hidden `
    -RedirectStandardOutput "$root\reports\server.log" `
    -RedirectStandardError  "$root\reports\server.err.log"

  Write-Output "kaiyang starting on $port"

  # 2026-11-14: 先起服务、再补简报。之前顺序相反，登录自愈任务在补简报阶段
  # 被系统终止（0xC000013A）时服务就永远没起来——11-10 / 11-14 两次断档都是这个原因。
  for ($i = 0; $i -lt 30; $i++) {
    Start-Sleep -Seconds 1
    if (Get-NetTCPConnection -LocalPort $port -State Listen -ErrorAction SilentlyContinue) { break }
  }
}

# 简报兜底（2026-11-01）: Watchdog 每小时也调用本脚本。07:10 后若今日简报
# 仍缺失（如开机补跑被系统异常终止），在这里补跑一次，避免整天没有简报。
if (-not $briefSpawned -and $now.Hour -ge 7 -and -not (Test-Path $todayBrief)) {
  # 2026-11-22: 不再固定等 75s——轮询数据库，等最近 30 分钟真的有数据落库
  # （最多 180s），避免生成"窗口内 0 条"的空壳简报（11-16/11-22 都踩过）。
  $probe = 'import sqlite3,sys,datetime; c=sqlite3.connect(r"F:\kaiyang\kaiyang.db",timeout=10); m=c.execute("select max(fetched_at) from intel_items").fetchone()[0]; sys.exit(0 if m and m > (datetime.datetime.utcnow()-datetime.timedelta(minutes=30)).isoformat(sep=" ") else 1)'
  Write-Output "today brief missing, wait for first fetch (max 180s)"
  for ($j = 0; $j -lt 12; $j++) {
    & $py -c $probe
    if ($LASTEXITCODE -eq 0) { Write-Output "fresh data found"; break }
    Start-Sleep -Seconds 15
  }
  Write-Output "today brief missing, catch-up run"
  & powershell.exe -NoProfile -ExecutionPolicy Bypass -File "F:\kaiyang\tools\kaiyang_brief.ps1"
}

# W2: 失败告警扫描（Watchdog 每小时调用；成败不阻塞）
& $py "$root\tools\alert_scan.py" 2>&1 | Out-Null

