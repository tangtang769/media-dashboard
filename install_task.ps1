# install_task.ps1 —— 注册 Windows 计划任务，每 2 小时自动刷新媒体看板
# 用法（管理员 PowerShell）：
#   powershell -ExecutionPolicy Bypass -File install_task.ps1
# 卸载：
#   Unregister-ScheduledTask -TaskName "媒体看板自动刷新" -Confirm:$false

$ErrorActionPreference = "Stop"

$TaskName = "媒体看板自动刷新"
$Root     = "E:\AI_Projects\wx_media_monitor"
$Py       = "C:\Users\Administrator\.workbuddy\binaries\python\envs\default\Scripts\python.exe"
$Script   = Join-Path $Root "auto_refresh.py"

if (-not (Test-Path $Py))     { throw "找不到 Python: $Py" }
if (-not (Test-Path $Script)) { throw "找不到脚本: $Script" }

# 已存在则先删除，避免重复
if (Get-ScheduledTask -TaskName $TaskName -ErrorAction SilentlyContinue) {
    Unregister-ScheduledTask -TaskName $TaskName -Confirm:$false
    Write-Host "已移除同名旧任务"
}

$action = New-ScheduledTaskAction `
    -Execute $Py `
    -Argument "`"$Script`"" `
    -WorkingDirectory $Root

# 从现在起每 2 小时一次，持续 1 天（之后按 REPETITION 循环，需配合 Duration）
$now = Get-Date
$first = $now.AddMinutes(2)   # 2 分钟后首次运行，便于验证

$trigger = New-ScheduledTaskTrigger -Once -At $first `
    -RepetitionInterval (New-TimeSpan -Hours 2) `
    -RepetitionDuration (New-TimeSpan -Days 3650)

$settings = New-ScheduledTaskSettingsSet `
    -AllowStartIfOnBatteries `
    -DontStopIfGoingOnBatteries `
    -StartWhenAvailable `
    -ExecutionTimeLimit (New-TimeSpan -Minutes 15) `
    -MultipleInstances IgnoreNew

# 用当前用户身份运行（任务无需保持应用开启）
$principal = New-ScheduledTaskPrincipal `
    -UserId $env:USERNAME `
    -LogonType Interactive `
    -RunLevel Limited

Register-ScheduledTask `
    -TaskName $TaskName `
    -Action $action `
    -Trigger $trigger `
    -Settings $settings `
    -Principal $principal `
    -Description "每 2 小时抓取 11 家媒体最新稿件并发布到 GitHub Pages" | Out-Null

Write-Host ""
Write-Host "已注册计划任务：$TaskName"
Write-Host ("  首次运行：{0}" -f $first.ToString("yyyy-MM-dd HH:mm:ss"))
Write-Host "  周期：每 2 小时"
Write-Host "  脚本：$Script"
Write-Host ""
Get-ScheduledTask -TaskName $TaskName | Select-Object TaskName, State | Format-List
