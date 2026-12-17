@echo off
rem Apre il sito con i risultati (la raccolta puo' continuare a girare nell'altra finestra).
cd /d "%~dp0"
echo Elaboro i dati nuovi e apro il sito nel browser...
py sito.py
pause
