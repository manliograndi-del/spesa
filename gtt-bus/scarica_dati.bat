@echo off
rem Scarica da GitHub i dati raccolti in automatico e li aggiunge al database di questo computer.
cd /d "%~dp0"
py -m pip install --quiet --disable-pip-version-check -r requirements.txt
py scarica_dati.py
echo.
echo Fatto. Per vedere i risultati: doppio clic su apri_sito.bat
pause
