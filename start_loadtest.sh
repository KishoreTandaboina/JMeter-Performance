#!/usr/bin/env sh
# Runs a load test from a settings file in config/ (see config/_template.cfg).
#   ./start_loadtest.sh                        list the tests in config/ and ask which one to run
#   ./start_loadtest.sh MyTest                 run config/MyTest.cfg
#   ./start_loadtest.sh path/to/settings.cfg   run another settings file
#   ./start_loadtest.sh MyTest --check         check Java, JMeter, plugins and the test's files
#   ./start_loadtest.sh MyTest --threads 5     options after the test override its settings file
#   ./start_loadtest.sh MyTest --confirm RUN   unattended run (CI); only for authorized targets
set -eu
cd "$(dirname "$0")"
PYTHON=${PYTHON:-python3}
command -v "$PYTHON" >/dev/null 2>&1 || PYTHON=python

if [ $# -eq 0 ]; then
    echo "Tests in config/:"
    for file in config/*.cfg; do
        name=$(basename "$file" .cfg)
        [ "$name" = local ] || [ "$name" = _template ] || [ "$name" = _report ] || [ ! -f "$file" ] || echo "  $name"
    done
    printf "Test to run (name or settings file): "
    read -r test
else
    test=$1
    shift
fi

case "$test" in
    *.cfg) settings=$test ;;
    *) settings=config/$test.cfg ;;
esac
if [ ! -f "$settings" ]; then
    echo "Settings file not found: $settings" >&2
    exit 1
fi
exec "$PYTHON" jmeter_tool.py --config "$settings" "$@"
