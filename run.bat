@echo off
chcp 65001 >nul
cd /d %~dp0
echo ============================================
echo  CampusMate 校园智能助手 - 启动服务
echo  访问地址: http://localhost:8000
echo ============================================
if not exist .venv\Scripts\python.exe (
    echo [提示] 未找到 .venv，请先执行: python -m venv .venv
    pause
    exit /b 1
)
.venv\Scripts\python.exe -m uvicorn app.main:app --host 0.0.0.0 --port 8000
pause
