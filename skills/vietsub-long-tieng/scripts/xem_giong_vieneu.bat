@echo off
chcp 65001 >nul
rem Cai VieNeu-TTS (neu chua co), in danh sach giong va tao file nghe thu tung giong

python -c "import vieneu" >nul 2>&1
if errorlevel 1 (
  echo Dang cai VieNeu-TTS, chi lam lan dau, co the mat vai phut...
  python -m pip install vieneu
  if errorlevel 1 goto :pipfail
)

python "%~dp0vietsub_dub.py" voices --out "%~dp0giong_mau_vieneu"
if errorlevel 1 goto :fail
start "" "%~dp0giong_mau_vieneu"
pause
exit /b

:pipfail
echo Cai VieNeu-TTS that bai. Hay chup man hinh loi gui lai.
pause
exit /b

:fail
echo Co loi khi tao giong mau. Hay chup man hinh loi gui lai.
pause
exit /b
