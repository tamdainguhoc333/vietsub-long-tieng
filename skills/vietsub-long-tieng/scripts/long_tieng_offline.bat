@echo off
chcp 65001 >nul
rem Keo tha file video vao day: long tieng bang giong Viet OFFLINE (piper, khong can mang)
if "%~1"=="" goto :noinput

python -c "import rapidocr_onnxruntime, cv2, deep_translator, piper, wordninja, fontTools" >nul 2>&1
if errorlevel 1 (
  echo Dang cai cac thu vien can thiet, chi lam lan dau...
  python -m pip install -r "%~dp0requirements.txt"
  if errorlevel 1 goto :pipfail
)

rem Tai giong offline neu chua co, khoang 64MB, chi lan dau
python "%~dp0vietsub_dub.py" get-voice
if errorlevel 1 goto :voicefail

python "%~dp0vietsub_dub.py" all "%~1" --engine piper --review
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

:voicefail
echo Tai giong offline that bai. Hay chup man hinh loi gui lai.
pause
exit /b
