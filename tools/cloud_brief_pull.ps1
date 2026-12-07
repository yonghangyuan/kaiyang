# 开阳 W2 — 拉取云端晨间简报（v2 实例）
# 每天 07:20 由计划任务 KaiyangCloudBriefPull 调用；也可手动运行。
$ErrorActionPreference = 'Stop'

$root = 'F:\kaiyang'
$dst = Join-Path $root 'reports\briefs\cloud'
New-Item -ItemType Directory -Force -Path $dst | Out-Null

$key = Join-Path $HOME '.ssh\dsh_tencent_deploy'
$remote = 'ubuntu@175.27.157.139:/home/ubuntu/kaiyang-v2/reports/briefs/latest.md'
$local = Join-Path $dst 'latest.md'

& scp -i $key -o BatchMode=yes -o ConnectTimeout=10 $remote $local 2>&1 | Out-Null
if ($LASTEXITCODE -ne 0) {
    Write-Output 'cloud brief pull FAILED'
    exit 1
}

$stamp = Get-Date -Format 'yyyy-MM-dd'
Copy-Item $local (Join-Path $dst ($stamp + '.md')) -Force
$size = (Get-Item $local).Length
Write-Output "cloud brief pulled: $size bytes -> $dst"
