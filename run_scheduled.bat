@echo off
rem 작업 스케줄러 전용: JIO_NO_PAUSE 로 끝날 때 pause 생략. 수동 실행은 run_daily.bat 사용.
setlocal
set "JIO_NO_PAUSE=1"
cd /d "%~dp0"
call "%~dp0run_daily.bat" %*
exit /b %ERRORLEVEL%
