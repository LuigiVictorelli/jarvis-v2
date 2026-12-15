@echo off
setlocal
set "PATH=%ProgramFiles(x86)%\Microsoft Visual Studio\Installer;%PATH%"
for /f "delims=" %%i in ('vswhere.exe -latest -products * -requires Microsoft.VisualStudio.Component.VC.Tools.x86.x64 -property installationPath') do set "VSROOT=%%i"
if not defined VSROOT (
    echo Install Visual Studio Desktop development with C++ and a Windows 11 SDK. 1>&2
    exit /b 1
)
call "%VSROOT%\VC\Auxiliary\Build\vcvars64.bat" >nul || exit /b 1
pushd "%~dp0" || exit /b 1
cl /nologo /std:c++20 /utf-8 /DUNICODE /D_UNICODE /MT /O2 /EHsc /W4 /LD frost.cpp /link /OUT:Frost.dll windowsapp.lib CoreMessaging.lib d3d11.lib d2d1.lib dwrite.lib user32.lib dwmapi.lib dxguid.lib
set "RESULT=%ERRORLEVEL%"
popd
exit /b %RESULT%
