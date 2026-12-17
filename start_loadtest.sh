#!/usr/bin/env sh
# Runs a load test from its settings file, testplans/<App>/config/<TestName>.cfg
# (see config/_template.cfg).
#   ./start_loadtest.sh                        list the tests in testplans/ and ask which one to run
#   ./start_loadtest.sh MyTest                 run testplans/<App>/config/MyTest.cfg
#   ./start_loadtest.sh path/to/settings.cfg   run another settings file
#   ./start_loadtest.sh MyTest --check         check Java, JMeter, plugins and the test's files
#   ./start_loadtest.sh MyTest --threads 5     options after the test override its settings file
#   ./start_loadtest.sh MyTest --confirm RUN   unattended run (CI); only for authorized targets
set -eu
cd "$(dirname "$0")"
PYTHON=${PYTHON:-python3}
command -v "$PYTHON" >/dev/null 2>&1 || PYTHON=python

if [ $# -eq 0 ]; then
    echo "Tests in testplans/ (application: test):"
    for file in testplans/*/config/*.cfg; do
        [ -f "$file" ] || continue
        app=$(basename "$(dirname "$(dirname "$file")")")
        echo "  $app: $(basename "$file" .cfg)"
    done
    printf "Test to run (name or settings file): "
    read -r test || test=""
else
    test=$1
    shift
fi

case "$test" in
    "") echo "No test chosen." >&2; exit 1 ;;
    *.cfg) settings=$test ;;
    *[!A-Za-z0-9_.-]* | .*) echo "Unsupported test name: $test (use letters, digits, _ . -, or a path to a .cfg file)" >&2; exit 1 ;;
    *)
        settings=""
        for file in testplans/*/config/"$test".cfg; do
            [ -f "$file" ] && { settings=$file; break; }
        done ;;
esac
if [ -z "$settings" ] || [ ! -f "$settings" ]; then
    echo "Settings file not found: $test (looked for testplans/*/config/$test.cfg)" >&2
    exit 1
fi
exec "$PYTHON" tools/jmeter_tool.py --config "$settings" "$@"
