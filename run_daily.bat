@echo off
setlocal
chcp 65001 >nul
set "PYTHONUTF8=1"
cd /d "%~dp0"

rem 스케줄 실행은 run_scheduled.bat 사용(설계서 §4)

title jio_english 데일리 영어

rem winget으로 설치한 ffmpeg(사용자 PATH) — 탐색기에서 더블클릭 실행 시에도 잡히도록
if exist "%LOCALAPPDATA%\Microsoft\WinGet\Links" (
  set "PATH=%LOCALAPPDATA%\Microsoft\WinGet\Links;%PATH%"
)

if exist ".venv\Scripts\activate.bat" (
  call ".venv\Scripts\activate.bat"
)

echo ========================================
echo  jio_english 시작  %date% %time%
echo  이 창이 열린 동안 작업이 진행 중입니다.
echo  (Gemini / YouTube / 음성 합성에 수 분 걸릴 수 있습니다)
echo ========================================
echo.

set "PYTHONPATH=%CD%\src"
rem -u : 로그가 줄 단위로 바로 찍히도록(버퍼링 끔)
python -u -m jio_english run %*
set "EXITCODE=%ERRORLEVEL%"

echo.
echo ========================================
if "%EXITCODE%"=="0" (
  echo  완료  %date% %time%  ^(exit 0^)
) else (
  echo  오류 종료  %date% %time%  exit %EXITCODE%
)
echo ========================================
echo.
if /i not "%JIO_NO_PAUSE%"=="1" (
  echo  로그를 확인한 뒤 창을 닫으려면 아무 키나 누르세요.
  pause >nul
)
exit /b %EXITCODE%
