@ECHO OFF
SETLOCAL
REM Runs a load test from a settings file in config\ (see config\_template.cfg).
REM   Start_LoadTest.bat                         list the tests in config\ and ask which one to run
REM   Start_LoadTest.bat MyTest                  run config\MyTest.cfg
REM   Start_LoadTest.bat path\to\settings.cfg    run another settings file
REM   Start_LoadTest.bat MyTest --check          check Java, JMeter, plugins and the test's files
REM   Start_LoadTest.bat MyTest --threads 5      options after the test override its settings file
REM   Start_LoadTest.bat MyTest --confirm RUN    unattended run (CI); only for authorized targets
REM Set CI or NO_PAUSE to skip the pause at the end.

CD /D "%~dp0"
SET "PYTHON=python"
WHERE python >NUL 2>NUL || SET "PYTHON=py -3"
SET "EXIT_CODE=1"

SET "SETTINGS=%~1"
IF DEFINED SETTINGS GOTO :resolve
ECHO Tests in config\:
FOR %%F IN (config\*.cfg) DO IF /I NOT "%%~nF"=="local" IF /I NOT "%%~nF"=="_template" IF /I NOT "%%~nF"=="_report" ECHO   %%~nF
SET /P "SETTINGS=Test to run (name or settings file): "
IF NOT DEFINED SETTINGS (ECHO No test chosen.& GOTO :end)

:resolve
IF /I "%SETTINGS:~-4%"==".cfg" IF EXIST "%SETTINGS%" GOTO :collect
IF EXIST "config\%SETTINGS%.cfg" (SET "SETTINGS=config\%SETTINGS%.cfg") ELSE (
    ECHO Settings file not found: %SETTINGS% ^(looked for config\%SETTINGS%.cfg^)
    GOTO :end
)

:collect
REM Pass every argument after the first one to jmeter_tool.py.
SET "OPTIONS="
SHIFT
:next_option
IF "%~1"=="" GOTO :run
SET OPTIONS=%OPTIONS% %1
SHIFT
GOTO :next_option

:run
%PYTHON% jmeter_tool.py --config "%SETTINGS%"%OPTIONS%
SET "EXIT_CODE=%ERRORLEVEL%"
ECHO.
IF "%EXIT_CODE%"=="0" (ECHO Completed successfully.) ELSE (ECHO Did not pass. Exit code: %EXIT_CODE%. See the messages above.)

:end
IF NOT DEFINED CI IF NOT DEFINED NO_PAUSE PAUSE
EXIT /B %EXIT_CODE%
