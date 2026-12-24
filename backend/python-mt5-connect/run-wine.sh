#!/bin/bash
set -eu
umask 077
ulimit -n 16384 2>/dev/null || true
root="$(cd "$(dirname "$0")" && pwd -P)"
runtime="${MT5_RUNTIME_DIR:-$HOME/.config/lex-risk/st/connect}"
wine="${MT5_WINE_BIN:-/Applications/MetaTrader 5 Manager.app/Contents/SharedSupport/wine/bin/wine}"
cd "$runtime"
if [[ ! -x "$wine" || ! -f py/python.exe || ! -r connect.env ]]; then
    echo "Check MT5_WINE_BIN, py/python.exe and connect.env in $PWD" >&2
    exit 1
fi

# Read literal KEY=value lines. Passwords can contain shell metacharacters.
while IFS= read -r line || [[ -n "$line" ]]; do
    line="${line%$'\r'}"
    [[ -z "$line" || "$line" == \#* ]] && continue
    [[ "$line" =~ ^[A-Za-z_][A-Za-z_0-9]*= ]] || { echo 'Invalid connect.env line' >&2; exit 1; }
    export "$line"
done < connect.env
: "${MT5_ACCESS_SERVER:?}" "${MANAGER_LOGIN:?}" "${MANAGER_PASSWORD:?}" "${AUTH_INTERNAL_TOKEN:?}"
export WINEPREFIX="$PWD/wine" WINEDEBUG=-all MVK_CONFIG_LOG_LEVEL=0
export WINEDLLOVERRIDES='mscoree,mshtml=;winemenubuilder.exe=d'
export MT5_SERVICE_MODE=all HTTP_ENABLED=true AUTH_ENABLED=true AUTH_MODE=internal
export MT5_WS_AUTH_TOKEN="$AUTH_INTERNAL_TOKEN"
export HTTP_HOST=127.0.0.1 GRPC_HOST=127.0.0.1 PROMETHEUS_METRICS_ENABLED=false
export HTTP_PORT="${HTTP_PORT:-18183}" GRPC_PORT="${GRPC_PORT:-19001}"
export MT5_POOL_MIN_CONNECTIONS="${MT5_POOL_MIN_CONNECTIONS:-10}" MT5_POOL_MAX_CONNECTIONS="${MT5_POOL_MAX_CONNECTIONS:-20}"
export MT5_POOL_SYNC_SYMBOLS="${MT5_POOL_SYNC_SYMBOLS:-1}"
export MT5_PUMPING_ENABLED=true MT5_PUMPING_MODE="${MT5_PUMPING_MODE:-standard}"
export MT5_WATCH_SYMBOLS="${MT5_WATCH_SYMBOLS-}"

native_py="${MT5_NATIVE_PYTHON:-$root/.venv/bin/python}"
if [[ "${MT5_NATIVE_EDGE:-1}" == "1" && -x "$native_py" ]]; then
    edge_port="$HTTP_PORT"
    wine_http_port="${MT5_WINE_HTTP_PORT:-$((edge_port + 1))}"
    bridge_port="${MT5_TRADE_BRIDGE_PORT:-$((edge_port + 2))}"
    export EDGE_HOST="$HTTP_HOST" EDGE_PORT="$edge_port"
    export MT5_WINE_HTTP_PORT="$wine_http_port" MT5_TRADE_BRIDGE_PORT="$bridge_port"

    HTTP_PORT="$wine_http_port" "$wine" "$PWD/py/python.exe" -B -u "Z:$root/server/server.py" &
    wine_pid=$!

    PYTHONPATH="$root/server" "$native_py" -B -u "$root/server/native_edge.py" &
    edge_pid=$!

    cleanup() {
        kill "$edge_pid" "$wine_pid" 2>/dev/null || true
        wait "$edge_pid" 2>/dev/null || true
        wait "$wine_pid" 2>/dev/null || true
    }
    trap cleanup SIGTERM SIGINT EXIT

    while kill -0 "$wine_pid" 2>/dev/null && kill -0 "$edge_pid" 2>/dev/null; do
        sleep 1
    done
    exit 1
fi

exec "$wine" "$PWD/py/python.exe" -B -u "Z:$root/server/server.py"
