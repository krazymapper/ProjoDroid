@echo off
rem Construit Hlemi.exe sans modifier la politique d'execution PowerShell du PC.
powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0construire_exe.ps1"
pause
