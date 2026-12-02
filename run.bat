@echo off
setlocal
cd /d "%~dp0"
uv run voicescope
if errorlevel 1 (
    echo.
    echo Could not start VoiceScope.
    echo Try: uv sync
    pause
)
endlocal
