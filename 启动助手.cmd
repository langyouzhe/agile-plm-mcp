@echo off
if /i "%~1"=="--setup" goto setup
if /i "%~1"=="--verify" goto verify
"%~dp0verify_agile.cmd" --interactive

:setup
"%~dp0verify_agile.cmd" --setup

:verify
"%~dp0verify_agile.cmd" --verify
