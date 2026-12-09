@echo off
setlocal
cd /d "%~dp0"

set "UV=uv"
where uv >nul 2>nul
if errorlevel 1 (
    if exist "%USERPROFILE%\.local\bin\uv.exe" (
        set "UV=%USERPROFILE%\.local\bin\uv.exe"
    ) else if exist "%USERPROFILE%\AppData\Roaming\Python\Python312\Scripts\uv.exe" (
        set "UV=%USERPROFILE%\AppData\Roaming\Python\Python312\Scripts\uv.exe"
    ) else (
        echo.
        echo Nie znaleziono uv.
        echo Zainstaluj uv: https://docs.astral.sh/uv/
        echo.
        pause
        exit /b 1
    )
)

echo Preparing dependencies...
"%UV%" sync
if errorlevel 1 (
    echo.
    echo Nie udalo sie zainstalowac zaleznosci.
    echo Sprobuj uruchomic: "%UV%" sync
    echo.
    pause
    exit /b 1
)

echo Starting VoiceScope...
"%UV%" run voicescope
set "APP_EXIT=%ERRORLEVEL%"
if not "%APP_EXIT%"=="0" (
    echo.
    echo VoiceScope zakonczyl sie bledem ^(kod %APP_EXIT%^).
    echo Sprawdz log: %APPDATA%\VoiceScope\logs\voicescope.log
    echo.
    pause
)
endlocal
exit /b %APP_EXIT%
