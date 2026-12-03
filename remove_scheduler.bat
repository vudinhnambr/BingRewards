@echo off
chcp 65001 >nul
title Huy Task Scheduler - Bing Rewards

echo ========================================================
echo   HUY TAC VU TU DONG CHAY BING REWARDS TREN WINDOWS
echo ========================================================
echo.

schtasks /delete /tn "BingRewardsDaily" /f >nul 2>&1
if %ERRORLEVEL% EQU 0 (
    echo [THANH CONG] Da xoa tac vu 'BingRewardsDaily' khoi Task Scheduler!
    echo Bot se khong con tu dong chay ngam tren may nay nua.
) else (
    echo [THONG BAO] Tac vu 'BingRewardsDaily' khong ton tai hoac da duoc xoa truoc do.
)

echo.
pause
