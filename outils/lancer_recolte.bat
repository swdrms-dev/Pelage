@echo off
chcp 65001 >nul
cd /d "%~dp0"
echo.
echo  Pelage - recolte des contacts publics de toiletteurs
echo  -----------------------------------------------------
echo  Departements a cibler (ex: 77 75 93), ou Entree pour toute la France :
set /p DEPTS=
set ARGS=
if not "%DEPTS%"=="" set ARGS=--dept %DEPTS%
where py >nul 2>nul
if %errorlevel%==0 (py -3 recolte_toiletteurs.py %ARGS%) else (python recolte_toiletteurs.py %ARGS%)
if errorlevel 9009 echo. & echo Python n est pas installe : https://www.python.org/downloads/ (coche "Add python.exe to PATH")
echo.
pause
