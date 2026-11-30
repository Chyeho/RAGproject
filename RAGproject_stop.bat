@echo off
chcp 936 >nul
setlocal enabledelayedexpansion
cd /d "%~dp0"

set "ENVFILE=docker\env\.env.dev"
set "TIMEOUT=%SystemRoot%\System32\timeout.exe"

echo ============================================================
echo   PrivRAG 一键停止
echo ============================================================
echo.

rem ------------------------------------------------------------------
rem 注意：uvicorn --reload 会派生一个子进程来真正监听端口，子进程
rem       继承了监听 socket。只杀主进程的话端口仍然被占（netstat 里
rem       显示的还是已死主进程的 PID）。所以这里用 taskkill /T 连子树
rem       一起杀，再按端口兜底。
rem ------------------------------------------------------------------
echo [1/3] 停止后端（端口 18000）...
call :killtree python.exe uvicorn
call :killport 18000

echo [2/3] 停止前端（端口 13000）...
call :killtree node.exe vite
call :killport 13000

rem ------------------------------------------------------------------
rem 停止容器：不带 -v，数据卷（MySQL 数据 / 向量库）全部保留
rem ------------------------------------------------------------------
echo [3/3] 停止 MySQL + Qdrant 容器（数据卷保留，数据不丢）...
docker compose --env-file "%ENVFILE%" down
if errorlevel 1 (
    echo [警告] docker compose down 返回失败，请确认 Docker Desktop 是否还在运行。
)

echo.
echo 端口检查：
call :checkport 18000
call :checkport 13000
echo.
echo ============================================================
echo   已停止。下次启动运行 RAGproject_start.bat
echo   数据库与向量库数据都保留在 Docker 数据卷里，不会丢。
echo ============================================================
echo.
%TIMEOUT% /t 8 >nul 2>nul
exit /b 0

rem ==================================================================
rem 子过程：按「进程名 + 命令行关键字」找到进程，杀掉整棵进程树
rem   %~1 = 进程名（python.exe / node.exe）
rem   %~2 = 命令行关键字（uvicorn / vite）
rem 只按进程名筛选，不会误杀本脚本自身的 cmd / powershell
rem ==================================================================
:killtree
for /f "usebackq tokens=*" %%p in (`powershell -NoProfile -Command "Get-CimInstance Win32_Process ^| Where-Object { $_.Name -eq '%~1' -and $_.CommandLine -match '%~2' } ^| Select-Object -ExpandProperty ProcessId"`) do (
    taskkill /F /T /PID %%p >nul 2>&1
)
exit /b 0

rem ==================================================================
rem 子过程：杀掉监听指定端口的进程，最多重试 6 轮
rem ==================================================================
:killport
set /a kp_tries=0
:kp_loop
set "kp_pid="
for /f "tokens=5" %%p in ('netstat -ano -p TCP ^| findstr /C:":%~1" ^| findstr /C:"LISTENING"') do set "kp_pid=%%p"
if not defined kp_pid goto :eof
taskkill /F /T /PID !kp_pid! >nul 2>&1
set /a kp_tries+=1
if !kp_tries! geq 6 goto :eof
%TIMEOUT% /t 1 /nobreak >nul 2>nul
goto kp_loop

rem ==================================================================
rem 子过程：检查端口是否已释放（进程退出有延迟，最多等 4 秒再下结论）
rem ==================================================================
:checkport
set /a cp_tries=0
:cp_loop
set "cp_pid="
for /f "tokens=5" %%p in ('netstat -ano -p TCP ^| findstr /C:":%~1" ^| findstr /C:"LISTENING"') do set "cp_pid=%%p"
if not defined cp_pid (
    echo   端口 %~1 已释放
    exit /b 0
)
set /a cp_tries+=1
if !cp_tries! geq 4 (
    echo   端口 %~1 仍被占用（PID !cp_pid!），可执行：taskkill /F /T /PID !cp_pid!
    exit /b 0
)
%TIMEOUT% /t 1 /nobreak >nul 2>nul
goto cp_loop
