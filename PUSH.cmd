@echo off
chcp 65001 >nul
cd /d "%~dp0"
echo Отправляю код Zodely на GitHub...
git push -u origin main
echo.
echo Готово. Окно можно закрыть.
pause