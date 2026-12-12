#!/bin/bash
# Bellwright dedicated server under Wine on Pelican: start script.
# Written into the server folder by the egg's install script; Reinstall puts back the current version.
# Server settings come from the egg variables (environment), not from this file.
#
# The launch line copies Donkey Crew's Bellwright Server Manager (ServerManager.Core, ServerCommandLine.Build):
#   Karvenia_08?listen -PlatformMode=<mode> [Steam flags] -ServerName="..." -SaveFile="..." -UserDir="..."
#   -ModsDir="..." MaxSessionPlayers=N -Port= -QueryPort= -PingPort= -ServerFpsCap= [-NetRevision=]
#   -unattended -LOG=... [extra args]
# with MIST_ADMIN_SECRET / MIST_ADMIN_PORT (admin channel) and MIST_SERVER_PASSWORD in the environment.

H="${BELLWRIGHT_HOME:-/home/container}"  # override only for testing
DATA="$H/ServerData"
WIN64="$H/Bellwright/Binaries/Win64"
HELPER="$H/bellwright-helper.py"
LOGFILE="$DATA/Saved/Logs/Bellwright.log"
cd "$H" || exit 1

say() { echo "[bellwright] $*"; }
# no pgrep needed; the [B] keeps grep from matching its own command line
server_running() { grep -qsa '[B]ellwrightServer' /proc/[0-9]*/cmdline; }
winpath() { printf 'Z:%s' "${1//\//\\}"; }

# ---- server executable (Shipping build first, like the manager)
EXE="$WIN64/BellwrightServer-Win64-Shipping.exe"
[ -f "$EXE" ] || EXE="$WIN64/BellwrightServer.exe"
if [ ! -f "$EXE" ]; then
    say "No server executable in $WIN64. Reinstall the server from the panel."
    exit 1
fi
# The server reads its Steam game id (1812450) from steam_appid.txt next to the exe.
[ "$(cat "$WIN64/steam_appid.txt" 2>/dev/null)" = "1812450" ] || printf '1812450' > "$WIN64/steam_appid.txt"
mkdir -p "$DATA/Mods" "$DATA/Saved/Config" "$DATA/Saved/Logs"

HAVE_PY=0
command -v python3 >/dev/null 2>&1 && HAVE_PY=1
[ "$HAVE_PY" = 1 ] || say "python3 is missing in this image: no mod sync, no graceful stop (Stop will kill the server)."

# ---- Workshop mods
if [ -n "${WORKSHOP_MODS// /}" ]; then
    if [ "${MOD_AUTO_UPDATE:-1}" = "1" ]; then
        ARGS=()
        for id in $(echo "$WORKSHOP_MODS" | tr ',;' '  '); do
            case "$id" in ''|*[!0-9]*) continue ;; esac
            ARGS+=(+workshop_download_item 1812450 "$id")
        done
        if [ ${#ARGS[@]} -gt 0 ]; then
            say "Downloading / updating $(( ${#ARGS[@]} / 3 )) Workshop mod(s)..."
            mkdir -p "$H/workshop" "$H/.steamcmd-home"
            # SteamCMD's HOME kept out of the server folder (see install script)
            HOME="$H/.steamcmd-home" ./steamcmd/steamcmd.sh +@sSteamCmdForcePlatformType windows +force_install_dir "$H/workshop" \
                +login anonymous "${ARGS[@]}" +quit | grep -E 'Success|ERROR|Downloading item' || true
        fi
    fi
fi
[ "$HAVE_PY" = 1 ] && python3 "$HELPER" mods

# ---- admin channel (loopback inside this container only)
MIST_ADMIN_PORT=""
MIST_ADMIN_SECRET=""
if [ "$HAVE_PY" = 1 ]; then
    MIST_ADMIN_PORT=$(python3 "$HELPER" port 2>/dev/null)
    MIST_ADMIN_SECRET=$(python3 "$HELPER" secret 2>/dev/null)
fi
case "$MIST_ADMIN_PORT" in ''|*[!0-9]*) MIST_ADMIN_PORT=$(( 40000 + RANDOM % 20000 )) ;; esac
[ -n "$MIST_ADMIN_SECRET" ] || MIST_ADMIN_SECRET=$(head -c 24 /dev/urandom | od -An -tx1 | tr -d ' \n')
export MIST_ADMIN_PORT MIST_ADMIN_SECRET
if [ -n "${SERVER_PASSWORD:-}" ]; then export MIST_SERVER_PASSWORD="$SERVER_PASSWORD"; else unset MIST_SERVER_PASSWORD; fi

# ---- launch line, written to a batch file so values with spaces reach the game quoted exactly
# like the manager does (-ServerName="My Server"); plain `wine exe args` would escape the quotes.
clean() { printf '%s' "$1" | tr -d '"%^&|<>\r\n' | tr -s ' ' | sed 's/^ *//; s/ *$//'; }
NAME=$(clean "${SERVER_NAME:-Bellwright Server}")
SAVE=$(clean "${SAVE_FILE:-World}")
MODE="${PLATFORM_MODE:-Steam}"
case "$MODE" in Steam|Crossplay|PlayStation|Xbox) ;; *) say "Unknown platform mode '$MODE', using Steam"; MODE=Steam ;; esac
FPS="${SERVER_FPS_CAP:-60}"
LINE="Karvenia_08?listen -PlatformMode=$MODE"
[ "$MODE" = "Steam" ] && LINE="$LINE -SteamServer=1 -SteamGSGameDir= -SteamGSProductName=Bellwright -SteamGSGameDesc=Bellwright"
[ -n "$NAME" ] && LINE="$LINE -ServerName=\"$NAME\""
[ -n "$SAVE" ] && LINE="$LINE -SaveFile=\"$SAVE\""
LINE="$LINE -UserDir=\"$(winpath "$DATA")\" -ModsDir=\"$(winpath "$DATA/Mods")\""
LINE="$LINE MaxSessionPlayers=${MAX_PLAYERS:-10} -Port=${SERVER_PORT} -QueryPort=${QUERY_PORT:-27165} -PingPort=${PING_PORT:-27265}"
LINE="$LINE -ServerFpsCap=$FPS"
[ -n "${NET_REVISION:-}" ] && LINE="$LINE -NetRevision=${NET_REVISION}"
LINE="$LINE -unattended -LOG=Bellwright.log"
EXTRA=$(clean "${EXTRA_ARGS:-}")
[ -n "$EXTRA" ] && LINE="$LINE $EXTRA"

printf '@echo off\r\ncd /d "%s"\r\n"%s" %s\r\n' "$(winpath "$WIN64")" "$(winpath "$EXE")" "$LINE" > "$H/bellwright-launch.bat"
say "Launching: $(basename "$EXE") $LINE"

# ---- graceful stop: countdown (players online), save, shutdown; Wine is stopped only as a last resort.
# An empty world pauses and can ignore shutdown, so then (helper exit 3, world already saved) wait only briefly.
stop_server() {
    local rc=2 wait=0
    if [ "$HAVE_PY" = 1 ]; then python3 "$HELPER" stop; rc=$?; fi
    case "$rc" in
        0) wait=120 ;;
        3) wait=20 ;;
        *) say "no graceful stop possible (admin channel failed), stopping Wine" ;;
    esac
    for _ in $(seq 1 $(( wait / 2 ))); do server_running || break; sleep 2; done
    if server_running; then
        [ "$rc" = 3 ] && say "empty server did not exit by itself (paused), stopping Wine; the world was saved"
        [ "$rc" = 0 ] && say "server still running after ${wait}s, stopping Wine"
        wineserver -k
    fi
}

# ---- console: Pelican's Stop button sends "stop"; also save / say / status
(
    while read -r cmd rest; do
        case "$cmd" in
            stop|shutdown|quit|exit) stop_server ;;
            save) [ "$HAVE_PY" = 1 ] && python3 "$HELPER" save ;;
            say|broadcast) [ "$HAVE_PY" = 1 ] && python3 "$HELPER" say "$rest" ;;
            status) [ "$HAVE_PY" = 1 ] && python3 "$HELPER" status ;;
            "") ;;
            *) say "Commands: stop, save, say <message>, status" ;;
        esac
    done
) < /dev/stdin &
CONSOLE_PID=$!

# ---- game log to the panel console (the engine writes nothing useful to stdout under Wine)
tail -n0 -F "$LOGFILE" 2>/dev/null &
TAIL_PID=$!

# ---- startup detection for the panel: the admin channel answers (and the world has loaded)
if [ "$HAVE_PY" = 1 ]; then
    # world settings (BW_* egg variables) are applied once the world has loaded, at every start
    ( python3 "$HELPER" ready && python3 "$HELPER" settings ) &
else
    ( sleep 90; echo "Bellwright server is ready (no python3: assumed after 90 s)" ) &
fi
READY_PID=$!

cleanup() { kill "$CONSOLE_PID" "$TAIL_PID" "$READY_PID" 2>/dev/null; }
trap cleanup EXIT
# A stop signal (the startup command uses exec, so it reaches this script) also stops gracefully.
STOPPING=0
on_signal() { [ "$STOPPING" = 1 ] && return; STOPPING=1; say "stop signal received"; stop_server; }
trap on_signal TERM INT

WINE_BIN=wine
command -v wine64 >/dev/null 2>&1 && WINE_BIN=wine64
say "Wine: $($WINE_BIN --version 2>/dev/null), platform $MODE, mods dir ServerData/Mods"
WINEDEBUG="${WINEDEBUG:--all}" $WINE_BIN cmd /c "$(winpath "$H/bellwright-launch.bat")" </dev/null
# cmd returns as soon as a GUI-subsystem exe has started; wait for every Wine process to end.
# In the background + wait, so a stop signal is handled at once instead of after Wine exits.
wineserver -w &
WAIT_PID=$!
while kill -0 "$WAIT_PID" 2>/dev/null; do wait "$WAIT_PID"; done
say "Server process ended."
