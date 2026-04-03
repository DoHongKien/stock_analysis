@echo off
chcp 65001 >nul
echo ============================================
echo  Dang tao shortcut tren Desktop...
echo ============================================

set "TARGET=%~dp0stock_gui.py"
set "ICON=%SystemRoot%\System32\shell32.dll"
set "DESKTOP=%USERPROFILE%\Desktop"
set "SHORTCUT=%DESKTOP%\Phan Tich Co Phieu.lnk"

:: Tim duong dan Python
for /f "delims=" %%i in ('where python 2^>nul') do set "PYTHON_EXE=%%i" & goto :found
echo [LOI] Khong tim thay Python. Hay cai Python truoc.
pause
exit /b 1

:found
echo Tim thay Python tai: %PYTHON_EXE%

:: Xay dung duong dan pythonw.exe (khong co cua so console)
set "PYTHONW_EXE=%PYTHON_EXE:python.exe=pythonw.exe%"
echo Dung: %PYTHONW_EXE%

:: Tao shortcut bang PowerShell - dung pythonw.exe de an terminal
powershell -NoProfile -Command "$ws = New-Object -ComObject WScript.Shell; $sc = $ws.CreateShortcut('%SHORTCUT%'); $sc.TargetPath = '%PYTHONW_EXE%'; $sc.Arguments = '%TARGET%'; $sc.WorkingDirectory = '%~dp0'; $sc.Description = 'Phan tich co phieu - Tho San Diem Vao'; $sc.IconLocation = '%SystemRoot%\System32\shell32.dll,13'; $sc.WindowStyle = 7; $sc.Save();"

if exist "%SHORTCUT%" (
    echo.
    echo [OK] Shortcut da duoc tao thanh cong!
    echo      Vi tri: %SHORTCUT%
    echo.
    echo Double-click "Phan Tich Co Phieu" tren Desktop de mo app.
    echo Terminal se KHONG hien ra nua.
) else (
    echo [LOI] Khong the tao shortcut. Thu chay lai voi quyen Admin.
)

echo.
pause
