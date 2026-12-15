@echo off
if /i "%~1"=="--setup" goto setup
if /i "%~1"=="--verify" goto verify
if /i "%~1"=="--agent" goto agent
"%~dp0verify_agile.cmd" --interactive

:setup
"%~dp0verify_agile.cmd" --setup

:verify
"%~dp0verify_agile.cmd" --verify

:agent
"%~dp0verify_agile.cmd" --agent
