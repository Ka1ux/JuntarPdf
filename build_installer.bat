@echo off
setlocal
REM ============================================================
REM  Gera o instalador JuntaPDF-Setup.exe (Inno Setup).
REM  Pre-requisito: dist\JuntaPDF.exe ja gerado (build.bat) e
REM  Inno Setup instalado (gratuito: https://jrsoftware.org/isdl.php).
REM ============================================================
cd /d "%~dp0"

set "ISCC=C:\Program Files (x86)\Inno Setup 6\ISCC.exe"
if not exist "%ISCC%" set "ISCC=C:\Program Files\Inno Setup 6\ISCC.exe"

if not exist "%ISCC%" (
    echo.
    echo Inno Setup nao encontrado.
    echo Baixe e instale (gratuito): https://jrsoftware.org/isdl.php
    echo Depois rode este arquivo novamente.
    pause
    exit /b 1
)

if not exist "dist\JuntaPDF.exe" (
    echo.
    echo dist\JuntaPDF.exe nao existe. Rode build.bat (ou build_protegido.bat) antes.
    pause
    exit /b 1
)

"%ISCC%" installer.iss
if errorlevel 1 (
    echo.
    echo ERRO ao gerar o instalador. Veja a mensagem acima.
    pause
    exit /b 1
)

echo.
echo ============================================================
echo  Instalador gerado em:  installer_output\JuntaPDF-Setup.exe
echo ============================================================
pause
