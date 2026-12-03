# Script huy tu dong chay Bing Rewards Bot trong Windows Task Scheduler

$TaskName = "BingRewardsDaily"

Write-Host "=====================================================" -ForegroundColor Cyan
Write-Host "     HUY TAC VU TU DONG CHAY BING REWARDS BOT       " -ForegroundColor Yellow
Write-Host "=====================================================" -ForegroundColor Cyan

try {
    $task = Get-ScheduledTask -TaskName $TaskName -ErrorAction SilentlyContinue
    if ($task) {
        Unregister-ScheduledTask -TaskName $TaskName -Confirm:$false
        Write-Host "[THANH CONG] Da huy tac vu '$TaskName' khoi Windows Task Scheduler!" -ForegroundColor Green
        Write-Host "Bot se khong con tu dong chay ngam tren may local nua." -ForegroundColor Green
    } else {
        Write-Host "[THONG BAO] Tac vu '$TaskName' khong ton tai trong he thong (chua tung dang ky hoac da duoc xoa truoc do)." -ForegroundColor Yellow
    }
} catch {
    Write-Host "[LOI] Khong the xoa tac vu: $_" -ForegroundColor Red
    Write-Host "Vui long chay PowerShell voi quyen 'Run as Administrator'." -ForegroundColor Yellow
}

Write-Host ""
Pause
