@echo off
chcp 65001 >nul
if "%~1"=="" goto :noinput

rem Tu cai thu vien neu chua co - chi chay lan dau
python -c "import rapidocr_onnxruntime, cv2, edge_tts, deep_translator, wordninja, fontTools" >nul 2>&1
if errorlevel 1 (
  echo Dang cai cac thu vien can thiet, chi lam lan dau...
  python -m pip install -r "%~dp0requirements.txt"
  if errorlevel 1 goto :pipfail
)

python "%~dp0vietsub_dub.py" all "%~1" --engine edge --voice vi-VN-NamMinhNeural --review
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
