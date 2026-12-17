@ECHO OFF
SETLOCAL
REM Runs a load test from its settings file, testplans\<App>\config\<TestName>.cfg
REM (see config\_template.cfg).
REM   Start_LoadTest.bat                         list the tests in testplans\ and ask which one to run
REM   Start_LoadTest.bat MyTest                  run testplans\<App>\config\MyTest.cfg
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
ECHO Tests in testplans\ (application: test):
FOR /D %%A IN (testplans\*) DO FOR %%F IN ("%%A\config\*.cfg") DO ECHO   %%~nxA: %%~nF
SET /P "SETTINGS=Test to run (name or settings file): "
IF NOT DEFINED SETTINGS (ECHO No test chosen.& GOTO :end)

:resolve
REM Allow only plain names and paths; anything else could be run as a command when expanded below.
SET SETTINGS | FINDSTR /R /X /C:"SETTINGS=[A-Za-z0-9_.:\\/ -]*" >NUL || (ECHO Unsupported characters in test name or settings path. Use letters, digits, _ . - : \ / and spaces.& GOTO :end)
IF /I "%SETTINGS:~-4%"==".cfg" IF EXIST "%SETTINGS%" GOTO :collect
FOR /D %%A IN (testplans\*) DO IF EXIST "%%A\config\%SETTINGS%.cfg" (
    SET "SETTINGS=%%A\config\%SETTINGS%.cfg"
    GOTO :collect
)
ECHO Settings file not found: %SETTINGS% ^(looked for testplans\*\config\%SETTINGS%.cfg^)
GOTO :end

:collect
REM Pass every argument after the first one to tools\jmeter_tool.py.
SET "OPTIONS="
SHIFT
:next_option
IF "%~1"=="" GOTO :run
SET OPTIONS=%OPTIONS% %1
SHIFT
GOTO :next_option

:run
%PYTHON% tools\jmeter_tool.py --config "%SETTINGS%"%OPTIONS%
SET "EXIT_CODE=%ERRORLEVEL%"
ECHO.
IF "%EXIT_CODE%"=="0" (ECHO Completed successfully.) ELSE (ECHO Did not pass. Exit code: %EXIT_CODE%. See the messages above.)

:end
IF NOT DEFINED CI IF NOT DEFINED NO_PAUSE PAUSE
EXIT /B %EXIT_CODE%
