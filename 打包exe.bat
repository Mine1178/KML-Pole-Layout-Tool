@echo off
chcp 65001 >nul
cd /d "%~dp0"
echo 正在打包为单文件 exe（约 8MB），首次打包约 1~2 分钟...
py -m PyInstaller --noconfirm --clean --onefile --windowed ^
  --name "KML线路布杆工具" ^
  --icon "assets\app_icon.ico" ^
  --exclude-module numpy --exclude-module pandas --exclude-module PIL ^
  --exclude-module matplotlib --exclude-module scipy --exclude-module openpyxl ^
  --exclude-module ssl --exclude-module urllib --exclude-module http ^
  --exclude-module email --exclude-module socketserver --exclude-module ftplib ^
  --exclude-module xmlrpc --exclude-module _zstd --exclude-module lzma ^
  --exclude-module bz2 --exclude-module decimal --exclude-module multiprocessing ^
  --exclude-module subprocess --exclude-module asyncio ^
  --exclude-module hashlib --exclude-module _hashlib ^
  --add-data "assets;assets" ^
  kml_line_to_poles.py

if exist "dist\KML线路布杆工具.exe" (
    echo.
    echo 打包成功： dist\KML线路布杆工具.exe
) else (
    echo.
    echo 打包失败，请查看上面的错误信息。
)
pause