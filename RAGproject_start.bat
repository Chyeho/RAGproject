@echo off
chcp 936 >nul
setlocal enabledelayedexpansion
cd /d "%~dp0"

set "ENVFILE=docker\env\.env.dev"
set "TIMEOUT=%SystemRoot%\System32\timeout.exe"

echo ============================================================
echo   PrivRAG 一键启动（启动方式二：容器跑中间件 + 本地跑前后端）
echo ============================================================
echo.

rem ------------------------------------------------------------------
rem 0. 检查 Docker 是否在运行
rem ------------------------------------------------------------------
docker info >nul 2>&1
if errorlevel 1 (
    echo [错误] 没有检测到正在运行的 Docker。
    echo        请先启动 Docker Desktop，等任务栏图标变为运行状态后再运行本脚本。
    echo.
    pause
    exit /b 1
)

rem ------------------------------------------------------------------
rem 1. 检查环境变量文件
rem ------------------------------------------------------------------
if not exist "%ENVFILE%" (
    echo [警告] 未找到 %ENVFILE%，正在从模板复制生成...
    copy "docker\env\.env.dev.example" "%ENVFILE%" >nul
    echo [提示] 已生成 %ENVFILE%。
    echo        请先填写 DASHSCOPE_API_KEY 与 OPENAI_API_KEY，然后重新运行本脚本。
    echo.
    pause
    exit /b 1
)

rem ------------------------------------------------------------------
rem 2. 启动基础设施容器（MODEL_MODE=remote 时不需要 ollama）
rem ------------------------------------------------------------------
echo [1/4] 启动 MySQL + Qdrant 容器...
docker compose --env-file "%ENVFILE%" up -d mysql qdrant
if errorlevel 1 (
    echo [错误] 容器启动失败。请检查 Docker Desktop 状态，或端口 16666 / 16333 是否被占用。
    echo.
    pause
    exit /b 1
)

rem ------------------------------------------------------------------
rem 3. 等待 MySQL 变成 healthy（后端启动前必须就绪）
rem ------------------------------------------------------------------
echo [2/4] 等待 MySQL 就绪（最长 120 秒）...
set /a waitsec=0
:waitdb
set "dbstate="
for /f "usebackq tokens=*" %%s in (`docker inspect --format "{{.State.Health.Status}}" privrag-mysql 2^>nul`) do set "dbstate=%%s"
if /i "!dbstate!"=="healthy" goto dbready
set /a waitsec+=2
if !waitsec! geq 120 goto dbtimeout
%TIMEOUT% /t 2 /nobreak >nul 2>nul
goto waitdb

:dbtimeout
echo [警告] MySQL 120 秒内未就绪，后端可能连不上数据库。
echo        排查：docker logs privrag-mysql
goto startservices

:dbready
echo       MySQL 已就绪（约 !waitsec! 秒）

:startservices
rem ------------------------------------------------------------------
rem 4. 后端：首次运行先装依赖，然后在新窗口启动
rem ------------------------------------------------------------------
if not exist "backend\.venv" (
    echo [提示] 首次运行，正在安装后端 Python 依赖（可能需要几分钟）...
    pushd backend
    call uv sync
    popd
)

echo [3/4] 在新窗口启动后端（端口 18000）...
start "PrivRAG-Backend" /d "%~dp0" powershell -NoProfile -ExecutionPolicy Bypass -File "scripts\start-backend.ps1"

rem ------------------------------------------------------------------
rem 5. 前端：首次运行先装依赖，然后在新窗口启动
rem ------------------------------------------------------------------
if not exist "frontend\node_modules" (
    echo [提示] 首次运行，正在安装前端依赖（可能需要几分钟）...
    pushd frontend
    call npm install
    popd
)

echo [4/4] 在新窗口启动前端（端口 13000）...
start "PrivRAG-Frontend" /d "%~dp0frontend" cmd /k "echo ============================================================ & echo   登录账号 : admin & echo   登录密码 : ChangeMe_Admin_2026 & echo   访问地址 : http://localhost:13000 & echo ============================================================ & echo. & npm run dev"

rem ------------------------------------------------------------------
rem 6. 等后端接口响应
rem ------------------------------------------------------------------
echo.
echo 等待后端接口就绪...
set /a waitsec=0
:waitapi
set "api="
for /f "usebackq tokens=*" %%c in (`curl -s -m 2 http://127.0.0.1:18000/api/health 2^>nul`) do set "api=%%c"
if not "!api!"=="" goto apiready
set /a waitsec+=3
if !waitsec! geq 60 goto apitimeout
%TIMEOUT% /t 3 /nobreak >nul 2>nul
goto waitapi

:apiready
echo [成功] 后端已就绪：!api!
goto summary

:apitimeout
echo [警告] 后端 60 秒内未响应，请查看 "PrivRAG-Backend" 窗口里的报错信息。

:summary
echo.
echo ============================================================
echo   启动完成
echo ------------------------------------------------------------
echo   前端页面 : http://localhost:13000
echo   接口文档 : http://localhost:18000/docs
echo   健康检查 : http://localhost:18000/api/health
echo   登录账号 : admin / ChangeMe_Admin_2026
echo ------------------------------------------------------------
echo   后端 / 前端各在一个独立窗口里运行，关掉窗口即停止该服务；
echo   要连数据库一起停，运行 RAGproject_stop.bat
echo ============================================================
echo.
echo   本窗口 20 秒后自动关闭（后端/前端窗口保持运行）
%TIMEOUT% /t 20 /nobreak >nul 2>nul
exit /b 0
