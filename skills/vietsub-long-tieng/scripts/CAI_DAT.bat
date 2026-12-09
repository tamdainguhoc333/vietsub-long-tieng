@echo off
chcp 65001 >nul
cd /d "%~dp0"
echo ==================================================
echo    CAI DAT BO CONG CU VIETSUB + LONG TIENG VIET
echo ==================================================
echo.
echo [1/5] Kiem tra Python...
python --version >nul 2>&1
if errorlevel 1 goto :nopython
python --version

echo.
echo [2/5] Kiem tra ffmpeg...
where ffmpeg >nul 2>&1
if errorlevel 1 goto :ffmpeg
echo Da co ffmpeg.

echo.
echo [3/5] Cai thu vien Python...
python -m pip install --upgrade pip
python -m pip install -r requirements.txt
if errorlevel 1 goto :pipfail

echo.
echo [4/5] Tai giong Viet offline - piper, khoang 64MB...
python vietsub_dub.py get-voice

echo.
echo [5/5] Giong VieNeu-TTS: hay hon, nhieu giong, cai them vai tram MB
choice /C YN /M "Cai VieNeu-TTS luon khong"
if errorlevel 2 goto :done
python -m pip install vieneu
if errorlevel 1 goto :pipfail
echo Lan dau dung VieNeu se tai them model, can mang va cho vai phut.

:done
echo.
echo ================== XONG ==================
echo Keo tha video vao mot trong cac file sau:
echo   long_tieng_vieneu.bat   - giong VieNeu, doi giong trong file
echo   chay_tat_ca.bat         - giong Edge nam, can mang
echo   long_tieng_offline.bat  - giong offline nu, khong can mang
echo Nghe thu giong VieNeu: xem_giong_vieneu.bat
pause
exit /b

:nopython
echo Chua co Python.
echo Hay cai Python 3.12 tu trang vua mo, khi cai NHO TICK o "Add python.exe to PATH".
echo Cai xong, chay lai file CAI_DAT.bat nay.
start "" https://www.python.org/downloads/windows/
pause
exit /b

:ffmpeg
echo Chua co ffmpeg, dang cai bang winget...
winget install -e --id Gyan.FFmpeg --accept-source-agreements --accept-package-agreements
echo.
echo Neu cai ffmpeg thanh cong: DONG cua so nay va chay lai CAI_DAT.bat de tiep tuc.
echo Neu loi: tai ffmpeg tai https://www.gyan.dev/ffmpeg/builds/ va them vao PATH.
pause
exit /b

:pipfail
echo Cai thu vien that bai. Hay chup man hinh loi gui lai.
pause
exit /b
