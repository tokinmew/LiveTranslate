@echo off
setlocal EnableExtensions DisableDelayedExpansion
cd /d "%~dp0.."
if errorlevel 1 exit /b 1
echo Photo and game text reader (optional, recommended)
echo.
echo Downloads one 26 MiB package from PyPI and keeps two model files (31 MiB)
echo in LiveTranslate's own data folder. The package and both files are checked
echo against pinned sizes and SHA-256, then scanned with Microsoft Defender.
echo Models: PP-OCRv6 small detection and recognition, Apache-2.0.
echo It reads signs, photos, game and VR text in Chinese, Japanese and Korean.
echo.
if not exist "backend\extra_scene_reader.py" goto incomplete
if not exist "runtime\python.exe" goto prepare
if not exist "runtime\ready.txt" goto prepare
goto install
:prepare
echo Run Setup.cmd first to prepare the local runtime, then open this file again.
goto failed
:install
if /i "%~1"=="--offline" goto offline
"runtime\python.exe" -I -B -X utf8 "backend\extra_scene_reader.py"
goto checked
:offline
"runtime\python.exe" -I -B -X utf8 "backend\extra_scene_reader.py" --offline
:checked
if errorlevel 1 goto failed
echo LiveTranslate uses the reader from its next screen read. No restart is needed.
if /i not "%~2"=="--non-interactive" pause
exit /b 0
:incomplete
echo Extract the whole ZIP, then open this file in the extracted folder.
:failed
if /i not "%~2"=="--non-interactive" pause
exit /b 1
