@echo off
rem SPDX-FileCopyrightText: 2026 XiaoLaoHus
rem SPDX-License-Identifier: MIT
setlocal
pushd "%~dp0"
if "%~1"=="" (
    python "%~dp0tools\desktop.py"
) else (
    python "%~dp0tools\desktop.py" "%~1"
)
set "RC=%ERRORLEVEL%"
popd
if "%RC%"=="0" exit /b 0
echo.
echo [LiteCAD-AI] Launch failed with exit code %RC%. Please read the messages above.
pause
exit /b %RC%
