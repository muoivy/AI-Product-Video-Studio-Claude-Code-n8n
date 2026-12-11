@echo off
setlocal
pushd "%~dp0" || exit /b 1
where py >nul 2>nul
if errorlevel 1 goto use_python
py -3 manage.py test-offline %*
goto finish
:use_python
where python >nul 2>nul
if errorlevel 1 goto no_python
python manage.py test-offline %*
goto finish
:no_python
echo Install Python 3.11+ first. See docs/INSTALLATION.md.
cmd /c exit 1
:finish
set "RESULT=%ERRORLEVEL%"
popd
if not "%RESULT%"=="0" echo Command failed. See the message above and docs/INSTALLATION.md.
pause
exit /b %RESULT%
