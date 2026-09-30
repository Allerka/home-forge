@echo off
rem Ships this copy's commits to the server and brings the server's back.
rem With no argument it only reports; --go deploys; --pull only brings
rem the server's commits here. scripts\deploy.py says
rem what each step does, and docs\HOSTING.md how the server is set up.
"%~dp0.venv\Scripts\python.exe" "%~dp0scripts\deploy.py" %*
