@echo off
chcp 65001 >nul
title Labirent Pilotu - LLM ile Otonom Drone
cd /d "%~dp0"

if not exist ".venv\Scripts\python.exe" (
  echo.
  echo  Ilk calistirma: Python ortami kuruluyor, bu bir kac dakika surebilir...
  echo.
  where uv >nul 2>nul
  if not errorlevel 1 (
    uv venv .venv --python 3.13
    uv pip install --python .venv\Scripts\python.exe -r requirements.txt
  ) else (
    py -3.13 -m venv .venv
    .venv\Scripts\python.exe -m pip install -r requirements.txt
  )
)

echo.
echo  Labirent Pilotu baslatiliyor. Tarayici kendiliginden acilacak.
echo  Kapatmak icin bu pencereyi kapatin.
echo.
.venv\Scripts\python.exe -m app.server
if errorlevel 1 (
  echo.
  echo  Sunucu baslatilamadi. 8765 portu baska bir program tarafindan kullaniliyor olabilir.
  pause
)
