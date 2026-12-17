@echo off
rem Avvia la raccolta dei dati GTT. Lasciare aperta questa finestra.
cd /d "%~dp0"
echo Controllo i programmi necessari...
py -m pip install --quiet --disable-pip-version-check -r requirements.txt
if errorlevel 1 (
  echo.
  echo Python non trovato o installazione non riuscita: vedi README.md
  pause
  exit /b 1
)
echo.
echo Raccolta avviata: NON chiudere questa finestra. I dati vanno nella cartella "dati".
echo.
py raccolta.py
pause
