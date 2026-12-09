@echo off
chcp 65001 >nul
rem ===== DOI GIONG O DONG DUOI. Go ten khong dau cung duoc, vd: Ngoc Huyen, Thuy Dung, Quang Son =====
rem ===== Danh sach giong: chay xem_giong_vieneu.bat                                           =====
set GIONG=Ngoc Huyen

if "%~1"=="" goto :noinput

python -c "import vieneu" >nul 2>&1
if errorlevel 1 (
  echo Dang cai VieNeu-TTS, chi lam lan dau, co the mat vai phut...
  python -m pip install vieneu
  if errorlevel 1 goto :pipfail
)
python -c "import rapidocr_onnxruntime, cv2, deep_translator, wordninja, fontTools" >nul 2>&1
if errorlevel 1 (
  echo Dang cai cac thu vien can thiet, chi lam lan dau...
  python -m pip install -r "%~dp0requirements.txt"
  if errorlevel 1 goto :pipfail
)

python "%~dp0vietsub_dub.py" all "%~1" --engine vieneu --voice "%GIONG%" --review
pause
exit /b

:noinput
echo Hay keo tha file video vao file .bat nay.
pause
exit /b

:pipfail
echo Cai thu vien that bai. Hay chup man hinh loi gui lai.
pause
exit /b
