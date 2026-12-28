@echo off
chcp 65001 >nul
title 돈줄스캐너 독립 24시간 레이더 - PC 로컬 엔진
cd /d "%~dp0"
echo ================================================================
echo   돈줄스캐너 독립 24시간 레이더 - PC 로컬 엔진 시작
echo    - 독립 엔진 · 기존 앱·서버 영향 0%% · 실돈 0원 · 출금 0건 · API 키 0건
echo    - data\ledger.json 에 영구 누적 저장 (리셋 안 됨 · 재시작해도 이어짐)
echo    - 브라우저 홈피가 자동으로 열립니다 (http://127.0.0.1:8787/index.html)
echo    - 중지: 이 창에서 Ctrl+C 또는 창 닫기 (원장은 그대로 보존)
echo ================================================================
where py >nul 2>nul
if %errorlevel%==0 (
  py -3 run_local_24h.py --interval-minutes 30 --runs 0
) else (
  python run_local_24h.py --interval-minutes 30 --runs 0
)
echo.
echo  중지되었습니다. data\ledger.json 의 누적 기록은 그대로 보존됩니다.
pause
