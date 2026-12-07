@echo off
setlocal EnableExtensions DisableDelayedExpansion

set "W6_QUICK="
if /i "%~1"=="--quick" set "W6_QUICK=--quick"
if not "%~1"=="" if not defined W6_QUICK goto usage
if not "%~2"=="" goto usage

pushd "%~dp0" || exit /b 1
if not exist "docker-compose.staging.yml" if exist "W6-ML-Staging\docker-compose.staging.yml" cd /d "W6-ML-Staging"
if not exist "docker-compose.staging.yml" goto missing_project
if not exist "docker-compose.w6-demo.yml" goto missing_project
if not exist "tools\staging\verify_w6.py" goto missing_project

where docker.exe >nul 2>&1
if errorlevel 1 (
    echo Docker CLI is unavailable. Install or open Docker Desktop, then open a new CMD window.
    goto failed
)
set "W6_ENGINE="
for /f "delims=" %%E in ('docker info --format "{{.OSType}}"') do set "W6_ENGINE=%%E"
if not defined W6_ENGINE (
    echo Start Docker Desktop and wait until the engine is running.
    goto failed
)
if /i not "%W6_ENGINE%"=="linux" (
    echo Switch Docker Desktop to Linux containers and try again.
    goto failed
)
docker compose version
if errorlevel 1 goto failed

set "STAGING_DEMO="
set "STAGING_API_IMAGE=pccom-w6-fast-api:local"
set "STAGING_AI_IMAGE=pccom-w6-fast-ai:local"
set "STAGING_MQTT_IMAGE=pccom-w6-fast-mqtt:local"
set "STAGING_WEB_IMAGE=pccom-w6-fast-web:local"
set "W6_RUNTIME=artifacts\w6-fast-runtime"
set "W6_RUNTIME_LEAF=w6-fast-runtime"
set "W6_PROJECT=pccom-w6-fast-demo"
set "W6_REPORTS=reports\w6-fast-demo"
set "W6_WEB_PORT=18086"
if not exist "artifacts\." (
    mkdir "artifacts"
    if errorlevel 1 goto failed
)

call :configure_runtime
if not exist "%W6_RUNTIME%" goto runtime_selected
call :verify_runtime
if not errorlevel 1 goto runtime_selected

echo Existing runtime is incomplete. Using a separate Docker project and fresh demo directory.
set "W6_RUNTIME=artifacts\w6-fast-recovery"
set "W6_RUNTIME_LEAF=w6-fast-recovery"
set "W6_PROJECT=pccom-w6-fast-recovery"
set "W6_REPORTS=reports\w6-fast-demo\recovery"
set "W6_WEB_PORT=18087"
if not exist "artifacts\." (
    mkdir "artifacts"
    if errorlevel 1 goto failed
)
call :configure_runtime

:runtime_selected
%W6_COMPOSE% --profile test config --quiet
if errorlevel 1 goto failed
if not exist "%W6_RUNTIME%" call :bootstrap
if errorlevel 1 goto failed
call :verify_runtime
if errorlevel 1 goto failed
set W6_COMPOSE=%W6_COMPOSE% --env-file "%W6_RUNTIME%\compose.env"
if not exist "%W6_REPORTS%\" mkdir "%W6_REPORTS%"
if errorlevel 1 goto failed

echo Building and starting the isolated W6 demo...
%W6_COMPOSE% up -d --build --wait --wait-timeout 300 web ingestion ai-telemetry-adapter
if errorlevel 1 goto failed
%W6_COMPOSE% restart ai-telemetry-adapter
if errorlevel 1 goto failed

echo Web demo http://127.0.0.1:%W6_WEB_PORT%/alarms
echo User staging-operator
echo Demo password file "%W6_RUNTIME%\secrets\operator_password"
if defined W6_QUICK (
    echo Checking F01 to F03 in quick mode...
) else (
    echo Checking F01 to F04. The F04 silence test takes about 3 minutes.
)
%W6_COMPOSE% --profile test run --rm -T verify-w6 python tools/staging/verify_w6.py %W6_QUICK% >"%W6_REPORTS%\alert-smoke.txt" 2>&1
set "W6_TEST_EXIT=%errorlevel%"
type "%W6_REPORTS%\alert-smoke.txt"
if not "%W6_TEST_EXIT%"=="0" goto failed

echo Measuring HTTP batches of 50...
call :benchmark
if errorlevel 1 goto failed

echo W6 demo checks completed. Evidence is in "%W6_REPORTS%".
popd
exit /b 0



:benchmark
rem Export reports from a disposable container to avoid write-mount differences on Windows.
set "W6_BENCH=pccom-w6-benchmark-%RANDOM%-%RANDOM%"
docker container inspect "%W6_BENCH%" >nul 2>&1
if not errorlevel 1 exit /b 1
%W6_COMPOSE% --profile test run -T --no-deps --name "%W6_BENCH%" verify-w6 python /verify/evaluate_api.py --csv /verify/at06_demo.csv --taxonomy at06-v1 --dataset-kind demo --environment docker-demo --batch-size 50 --warmup-batches 0 --reuse-connection --health-url http://ai-inference:8000/health --url http://ai-inference:8000/api/v1/ai/predict-anomaly --out-dir /tmp/w6-reports --check-targets
set "W6_BENCH_EXIT=%errorlevel%"
docker container inspect "%W6_BENCH%" >nul 2>&1
if errorlevel 1 exit /b 1
docker cp "%W6_BENCH%:/tmp/w6-reports/." "%W6_REPORTS%"
set "W6_EXPORT_EXIT=%errorlevel%"
docker rm "%W6_BENCH%" >nul
if not "%W6_BENCH_EXIT%"=="0" exit /b %W6_BENCH_EXIT%
exit /b %W6_EXPORT_EXIT%

:configure_runtime
set "STAGING_DIR=./%W6_RUNTIME:\=/%"
set "W6_COMPOSE=docker compose -p %W6_PROJECT% -f docker-compose.staging.yml -f docker-compose.w6-demo.yml"
exit /b 0

:verify_runtime
for %%F in (compose.env registry.json acl secrets\db_admin secrets\db_api secrets\db_ai secrets\db_ingestion secrets\jwt secrets\operator_password secrets\signing) do (
    if not exist "%W6_RUNTIME%\%%F" (
        echo Missing "%W6_RUNTIME%\%%F".
        exit /b 1
    )
)
for %%D in (server svc-health svc-ingestion svc-ai-inference svc-web-gateway svc-test) do for %%F in (ca.crt client.crt client.key) do (
    if not exist "%W6_RUNTIME%\pki\%%D\%%F" (
        echo Missing "%W6_RUNTIME%\pki\%%D\%%F".
        exit /b 1
    )
)
rem Let Compose parse the env file, including LF files created in the Linux container.
set "W6_DEMO_MARKER="
for /f "tokens=1,* delims==" %%A in ('%W6_COMPOSE% --env-file "%W6_RUNTIME%\compose.env" --profile test config --environment') do if "%%A"=="STAGING_DEMO" if "%%B"=="1" set "W6_DEMO_MARKER=1"
if not defined W6_DEMO_MARKER (
    echo Expected STAGING_DEMO=1 in "%W6_RUNTIME%\compose.env".
    exit /b 1
)
exit /b 0

:bootstrap
%W6_COMPOSE% build api
if errorlevel 1 exit /b 1
set "W6_INIT=pccom-w6-init-%RANDOM%-%RANDOM%"
set "W6_TEMP_RUNTIME=%W6_RUNTIME%-init-%RANDOM%-%RANDOM%"
if exist "%W6_TEMP_RUNTIME%" exit /b 1
docker create --name "%W6_INIT%" "%STAGING_API_IMAGE%" python tools/staging/bootstrap.py --host localhost --demo --directory /tmp/w6-runtime >nul
if errorlevel 1 exit /b 1
docker start -a "%W6_INIT%"
if errorlevel 1 goto bootstrap_failed
set "W6_INIT_EXIT="
for /f "delims=" %%I in ('docker inspect --format "{{.State.ExitCode}}" "%W6_INIT%"') do set "W6_INIT_EXIT=%%I"
if not "%W6_INIT_EXIT%"=="0" goto bootstrap_failed

rem Generate credentials inside Linux before copying the demo files to Windows.
docker cp "%W6_INIT%:/tmp/w6-runtime" "%W6_TEMP_RUNTIME%"
if errorlevel 1 goto bootstrap_failed
if not exist "%W6_TEMP_RUNTIME%\compose.env" goto bootstrap_failed
docker rm "%W6_INIT%" >nul
if errorlevel 1 exit /b 1
if exist "%W6_RUNTIME%" exit /b 1
ren "%W6_TEMP_RUNTIME%" "%W6_RUNTIME_LEAF%"
exit /b %errorlevel%

:bootstrap_failed
docker rm "%W6_INIT%" >nul 2>&1
echo Unable to initialize the isolated demo runtime.
exit /b 1

:missing_project
echo Place this file in the extracted W6-ML-Staging folder or directly above it.
goto failed

:usage
echo Usage: %~nx0 [--quick]
exit /b 2

:failed
echo W6 demo stopped. See the error above and any files in "reports\w6-fast-demo".
popd
exit /b 1
