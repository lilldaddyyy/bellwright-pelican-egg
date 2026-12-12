#!/bin/bash
# Bellwright dedicated server (Windows build, run under Wine) - Pelican install script
#
# Server files: /mnt/server      Install image: ghcr.io/parkervcp/installers:debian
#
# Installs the WINDOWS depot of Steam app 4664430 (the only build there is), plus SteamCMD in
# /mnt/server/steamcmd, which the yolks:wine_* runtime image uses for AUTO_UPDATE and this egg's
# start script uses for Workshop mods (game 1812450).
# World saves, config and mods live in /mnt/server/ServerData (the game's -UserDir). Reinstalling
# never deletes ServerData.

if [[ "${STEAM_USER}" == "" ]] || [[ "${STEAM_PASS}" == "" ]]; then
    echo "Steam user is not set, using anonymous."
    STEAM_USER=anonymous
    STEAM_PASS=""
    STEAM_AUTH=""
fi

cd /tmp
mkdir -p /mnt/server/steamcmd /mnt/server/steamapps
curl -sSL -o steamcmd.tar.gz https://steamcdn-a.akamaihd.net/client/installer/steamcmd_linux.tar.gz
tar -xzf steamcmd.tar.gz -C /mnt/server/steamcmd
cd /mnt/server/steamcmd
chown -R root:root /mnt
# SteamCMD's HOME must NOT be the install folder: with HOME=/mnt/server it can treat its own files as the game
# library and fail in preallocation, reported as "Missing configuration" (found by a second, independent build).
export HOME=/tmp/steamcmd-home
mkdir -p "$HOME"

# Stale SteamCMD metadata can point at a manifest Steam no longer serves ('Access Denied').
rm -rf /mnt/server/Steam/appcache /mnt/server/Steam/depotcache \
    /mnt/server/steamapps/appmanifest_${SRCDS_APPID}.acf /mnt/server/steamapps/downloading

# The platform flag must come BEFORE +login, or SteamCMD fails with "Missing configuration"
# (lesson from the Palworld Wine egg).
./steamcmd.sh +@sSteamCmdForcePlatformType windows +force_install_dir /mnt/server \
    +login ${STEAM_USER} ${STEAM_PASS} ${STEAM_AUTH} \
    +app_update ${SRCDS_APPID} $( [[ -z ${SRCDS_BETAID} ]] || printf %s "-beta ${SRCDS_BETAID}" ) \
    $( [[ -z ${SRCDS_BETAPASS} ]] || printf %s "-betapassword ${SRCDS_BETAPASS}" ) validate +quit

mkdir -p /mnt/server/.steam/sdk32 /mnt/server/.steam/sdk64
cp -v linux32/steamclient.so /mnt/server/.steam/sdk32/steamclient.so
cp -v linux64/steamclient.so /mnt/server/.steam/sdk64/steamclient.so

if [ ! -f /mnt/server/Bellwright/Binaries/Win64/BellwrightServer-Win64-Shipping.exe ] && \
   [ ! -f /mnt/server/Bellwright/Binaries/Win64/BellwrightServer.exe ]; then
    echo "#########################################################"
    echo "# [ERROR] SteamCMD finished but no Bellwright server exe"
    echo "# is in Bellwright/Binaries/Win64. Check the log above,"
    echo "# then Reinstall."
    echo "#########################################################"
fi
printf '1812450' > /mnt/server/Bellwright/Binaries/Win64/steam_appid.txt 2>/dev/null

mkdir -p /mnt/server/ServerData/Mods /mnt/server/ServerData/Saved/Config /mnt/server/ServerData/Saved/Logs /mnt/server/workshop

cat > /mnt/server/bellwright-start.sh <<'BELLWRIGHT_START_EOF'
@@START_SCRIPT@@
BELLWRIGHT_START_EOF
chmod +x /mnt/server/bellwright-start.sh

cat > /mnt/server/bellwright-helper.py <<'BELLWRIGHT_HELPER_EOF'
@@HELPER_SCRIPT@@
BELLWRIGHT_HELPER_EOF
chmod +x /mnt/server/bellwright-helper.py

echo "-----------------------------------------"
echo "Installation completed."
echo "Runtime: a yolks:wine_* image. Allocations: game port (primary) + QUERY_PORT + PING_PORT."
echo "Mods: put Workshop ids in the Workshop Mods variable, in load order (copy them in by hand: see README)."
echo "-----------------------------------------"
