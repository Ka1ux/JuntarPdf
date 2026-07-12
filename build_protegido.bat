@echo off
setlocal
REM ============================================================
REM  JuntaPDF - build com CODIGO CRIPTOGRAFADO/OFUSCADO (PyArmor)
REM
REM  IMPORTANTE (licenca): a versao trial do PyArmor NAO permite
REM  uso comercial. Para uso empresarial, adquira a licenca Basic
REM  (ou superior) em https://pyarmor.dashingsoft.com/
REM
REM  Usa o MESMO JuntaPDF.spec do build simples (fonte unica).
REM  Sintaxe do pack: https://pyarmor.readthedocs.io/en/latest/topic/repack.html
REM ============================================================

cd /d "%~dp0"

echo [1/4] Criando ambiente virtual...
python -m venv .venv || goto :erro
call .venv\Scripts\activate.bat || goto :erro

echo [2/4] Instalando dependencias (versoes travadas)...
python -m pip install --upgrade pip || goto :erro
python -m pip install -r requirements-dev.txt || goto :erro
python -m pip install pyarmor || goto :erro

echo [3/4] Rodando a suite de testes...
python -m pytest tests -q || goto :erro_teste

echo [4/4] Ofuscando e empacotando (PyArmor + PyInstaller via spec)...
pyarmor gen --pack JuntaPDF.spec -r run.py app || goto :erro

echo.
echo ============================================================
echo  Pronto! Executavel protegido em: dist\JuntaPDF.exe
echo  (O codigo dentro dele esta criptografado pelo PyArmor.)
echo ============================================================
pause
exit /b 0

:erro_teste
echo.
echo ERRO: os testes falharam. O build foi ABORTADO de proposito.
pause
exit /b 1

:erro
echo.
echo ERRO: uma etapa falhou. Veja a mensagem acima.
echo Dica: rode "pyarmor --version" para confirmar a instalacao do PyArmor.
pause
exit /b 1
