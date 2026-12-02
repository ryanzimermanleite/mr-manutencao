@echo off
rem Confere se o site esta completo no servidor, sem enviar nem apagar nada.
rem Pede servidor, usuario e senha na hora; a senha nao fica salva em lugar nenhum.
setlocal
cd /d "%~dp0.."
python -X utf8 ferramentas\enviar_ftp.py --conferir
echo.
pause
