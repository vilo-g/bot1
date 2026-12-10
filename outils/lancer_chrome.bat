@echo off
rem Ouvre un Chrome reserve au bot (profil separe, port de debogage 9222).
rem Ferme d'abord tes autres fenetres Chrome.
set "CHROME=C:\Program Files\Google\Chrome\Application\chrome.exe"
if not exist "%CHROME%" set "CHROME=C:\Program Files (x86)\Google\Chrome\Application\chrome.exe"
if not exist "%CHROME%" (
  echo Chrome est introuvable. Modifie la ligne CHROME dans ce fichier.
  pause
  exit /b 1
)
rem (les 3 options --disable-... : le jeu tourne normalement meme quand son onglet ou sa fenetre est cache)
start "" "%CHROME%" --remote-debugging-port=9222 --user-data-dir="%~dp0..\profil-chrome" --disable-background-timer-throttling --disable-backgrounding-occluded-windows --disable-renderer-backgrounding "https://empire.goodgamestudios.com/"
