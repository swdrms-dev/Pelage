@echo off
chcp 65001 >nul
cd /d "%~dp0"
title Pelage - campagne email
set PY=python
where py >/dev/null 2>/dev/null && set PY=py -3
:menu
cls
echo.
echo   PELAGE - campagne email aux toiletteurs (gratuit, via Gmail)
echo   ------------------------------------------------------------
echo   1. M envoyer un email de TEST
echo   2. Envoyer le lot du jour (50 max)
echo   3. Lire les reponses et les STOP
echo   4. Relancer ceux qui n ont pas repondu
echo   5. Bilan de la campagne
echo   6. Quitter
echo.
set /p CHOIX=  Ton choix : 
if "%CHOIX%"=="1" %PY% envoi_campagne.py test
if "%CHOIX%"=="2" %PY% envoi_campagne.py envoyer
if "%CHOIX%"=="3" %PY% envoi_campagne.py reponses
if "%CHOIX%"=="4" %PY% envoi_campagne.py relancer
if "%CHOIX%"=="5" %PY% envoi_campagne.py bilan
if "%CHOIX%"=="6" exit /b
echo.
pause
goto menu
