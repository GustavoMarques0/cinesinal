@echo off
setlocal
set "URL=http://127.0.0.1:8000/"
set "PYTHON=%LOCALAPPDATA%\Programs\Python\Python313\python.exe"
if not exist "%PYTHON%" set "PYTHON=python.exe"

curl.exe --fail --silent --show-error --max-time 2 --output NUL "%URL%" >NUL 2>&1
if not errorlevel 1 goto abrir

start "CineSinal - servidor" /min "%PYTHON%" "%~dp0app.py"
for /L %%i in (1,1,30) do (
  curl.exe --fail --silent --max-time 1 --output NUL "%URL%" >NUL 2>&1
  if not errorlevel 1 goto abrir
  timeout /t 1 /nobreak >NUL
)

echo O servidor nao respondeu. Confira a janela minimizada "CineSinal - servidor".
pause
exit /b 1

:abrir
start "" "%URL%"
exit /b 0

