@echo off
chcp 65001 >nul
cd /d "%~dp0"
title Pelage - recolte des toiletteurs
echo  Pelage - recolte des contacts publics de toiletteurs (France entiere)
echo.
where py >nul 2>nul
if %errorlevel%==0 (py -3 -u recolte_toiletteurs.py) else (python -u recolte_toiletteurs.py)
if errorlevel 9009 echo Python n est pas installe : https://www.python.org/downloads/
echo.
echo  TERMINE - tu peux fermer cette fenetre.
pause >nul
