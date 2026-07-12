@echo off
setlocal
REM ============================================================
REM  JuntaPDF - build do executavel (.exe)
REM  Gera dist\JuntaPDF.exe com o Python ja embutido.
REM  A pessoa que receber NAO precisa instalar Python.
REM ============================================================

REM Sempre trabalhar na pasta deste script (rodar "como admin" muda o cwd).
cd /d "%~dp0"

echo [1/4] Criando ambiente virtual...
python -m venv .venv || goto :erro
call .venv\Scripts\activate.bat || goto :erro

echo [2/4] Instalando dependencias (versoes travadas)...
python -m pip install --upgrade pip || goto :erro
python -m pip install -r requirements-dev.txt || goto :erro

echo [3/4] Rodando a suite de testes...
python -m pytest tests -q || goto :erro_teste

echo [4/4] Gerando o executavel...
pyinstaller JuntaPDF.spec --noconfirm || goto :erro

echo.
echo ============================================================
echo  Pronto! O executavel esta em:  dist\JuntaPDF.exe
echo ============================================================
pause
exit /b 0

:erro_teste
echo.
echo ERRO: os testes falharam. O build foi ABORTADO de proposito -
echo nao entregue um executavel com testes quebrados.
pause
exit /b 1

:erro
echo.
echo ERRO: uma etapa falhou. Veja a mensagem acima.
pause
exit /b 1
