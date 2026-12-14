@echo off
chcp 65001 >nul
setlocal
title Labirent Pilotu - LLM ile Otonom Drone
cd /d "%~dp0"
set "VPY=.venv\Scripts\python.exe"

rem --- Ortam hazir ve paketler yukleniyorsa dogrudan baslat ---------------
if exist "%VPY%" (
  "%VPY%" -c "import mujoco, numpy, aiohttp" >nul 2>nul
  if not errorlevel 1 goto :baslat
  echo.
  echo  Python ortami eksik ya da bozuk, yeniden kuruluyor...
  rmdir /s /q ".venv" 2>nul
)

rem --- Ilk kurulum ---------------------------------------------------------
echo.
echo  Ilk calistirma: Python ortami kuruluyor, bu bir kac dakika surebilir...
echo.
call :kur
if errorlevel 2 goto :hata_python
if errorlevel 1 goto :hata_paket

"%VPY%" -c "import mujoco, numpy, aiohttp" >nul 2>nul
if errorlevel 1 goto :hata_import

:baslat
echo.
echo  Labirent Pilotu baslatiliyor. Tarayici kendiliginden acilacak.
echo  Kapatmak icin bu pencereyi kapatin.
echo.
"%VPY%" -m app.server
if errorlevel 1 (
  echo.
  echo  Sunucu kapandi. Nedeni yukaridaki mesajda yaziyor.
  pause
)
exit /b

rem --- Kurulum: 0 = tamam, 1 = paketler kurulamadi, 2 = uygun Python yok ----
:kur
where uv >nul 2>nul
if not errorlevel 1 (
  uv venv .venv --python 3.13 && uv pip install --python "%VPY%" -r requirements.txt && exit /b 0
  echo.
  echo  uv ile kurulum basarisiz oldu, sistemdeki Python ile deneniyor...
  rmdir /s /q ".venv" 2>nul
)
rem Desteklenen surumler: 3.12, 3.13, 3.14 (once 3.13 denenir)
for %%V in (3.13 3.14 3.12) do (
  py -%%V -c "pass" >nul 2>nul
  if not errorlevel 1 (
    echo  Python %%V bulundu.
    py -%%V -m venv .venv || exit /b 1
    "%VPY%" -m pip install -r requirements.txt || exit /b 1
    exit /b 0
  )
)
python -c "import sys; sys.exit(0 if (3, 12) <= sys.version_info[:2] <= (3, 14) else 1)" >nul 2>nul
if not errorlevel 1 (
  echo  PATH uzerindeki Python kullaniliyor.
  python -m venv .venv || exit /b 1
  "%VPY%" -m pip install -r requirements.txt || exit /b 1
  exit /b 0
)
exit /b 2

rem --- Hata mesajlari ------------------------------------------------------
:hata_python
echo.
echo  [HATA] Uygun Python bulunamadi. Bu proje Python 3.12, 3.13 veya 3.14 ister.
echo  python.org adresinden Python 3.13 kurun (kurulumda "Add python.exe to PATH"
echo  kutusunu isaretleyin) ve BASLAT.bat'i tekrar calistirin.
goto :hata_son

:hata_paket
echo.
echo  [HATA] Python paketleri kurulamadi. Internet baglantisini kontrol edin;
echo  ayrinti yukaridaki hata mesajinda.
goto :hata_son

:hata_import
echo.
echo  [HATA] Paketler kuruldu ama MuJoCo yuklenemedi.
echo  En sik neden: klasor yolu cok uzun (Windows 260 karakter siniri).
echo  Projeyi C:\projeler\drone-labirent gibi kisa bir klasore tasiyip tekrar deneyin.
echo  Su anki klasor: %CD%
"%VPY%" -c "import mujoco" 2>&1 | findstr /i "error"
goto :hata_son

:hata_son
rmdir /s /q ".venv" 2>nul
echo.
pause
exit /b 1
