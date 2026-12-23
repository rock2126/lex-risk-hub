#!/bin/bash
# Run the full connector in the foreground, keeping SDK data outside the checkout.
set -eu
umask 077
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
export MT5_POOL_MIN_CONNECTIONS="${MT5_POOL_MIN_CONNECTIONS:-1}" MT5_POOL_MAX_CONNECTIONS="${MT5_POOL_MAX_CONNECTIONS:-2}"
export MT5_PUMPING_ENABLED=true MT5_PUMPING_MODE="${MT5_PUMPING_MODE:-orders}"
export MT5_WATCH_SYMBOLS="${MT5_WATCH_SYMBOLS-}"
exec "$wine" "$PWD/py/python.exe" -B -u "Z:$root/server/server.py"
