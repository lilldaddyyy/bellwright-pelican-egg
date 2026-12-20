#!/usr/bin/env python3
"""Build ../egg-bellwright-wine.json (Pelican, PLCN_v3) and ../egg-bellwright-wine-pterodactyl.json (PTDL_v2)
from install.sh, bellwright-start.sh and bellwright-helper.py.

Run:  python3 build-egg.py      (from this folder)
Edit the three source files, not the JSON; then rebuild and re-import the egg in Pelican.
"""
import datetime
import json
import os

HERE = os.path.dirname(os.path.abspath(__file__))
OUT = os.path.join(HERE, "..", "egg-bellwright-wine.json")
OUT_PTDL = os.path.join(HERE, "..", "egg-bellwright-wine-pterodactyl.json")
STARTUP = "exec bash ./bellwright-start.sh"  # exec: a stop signal reaches the script, not a wrapper shell


def read(name):
    with open(os.path.join(HERE, name), encoding="utf-8") as f:
        return f.read().rstrip("\n")


start, helper, install = read("bellwright-start.sh"), read("bellwright-helper.py"), read("install.sh")
for marker, body in (("BELLWRIGHT_START_EOF", start), ("BELLWRIGHT_HELPER_EOF", helper)):
    assert marker not in body, f"{marker} appears inside an embedded file"
install = install.replace("@@START_SCRIPT@@", start).replace("@@HELPER_SCRIPT@@", helper)
assert "@@" not in install


def var(name, env, default, desc, rules, viewable=True, editable=True):
    return {"name": name, "description": desc, "env_variable": env, "default_value": default,
            "user_viewable": viewable, "user_editable": editable, "rules": rules, "sort": None}


variables = [
    var("Server Name", "SERVER_NAME", "Bellwright Server",
        "Name shown in the server browser. No double quotes or % ^ & | < >.",
        ["required", "string", "max:80", "not_regex:/[\"%^&\\x7C<>]/"]),
    var("Server Password", "SERVER_PASSWORD", "",
        "Join password. Empty = no password. Passed to the game in MIST_SERVER_PASSWORD, never on the command line.",
        ["nullable", "string", "max:64"]),
    var("Max Players", "MAX_PLAYERS", "10", "Maximum players online at once (MaxSessionPlayers).",
        ["required", "integer", "between:1,64"]),
    var("Save File", "SAVE_FILE", "World", "World save name (-SaveFile). The save lives in ServerData/Saved/SaveGames.",
        ["required", "string", "max:64", "regex:/^[A-Za-z0-9_-]+$/"]),
    var("Platform Mode", "PLATFORM_MODE", "Crossplay",
        "Who can join: Steam (Steam players only), Crossplay (Steam + Microsoft Store/Xbox + PlayStation), "
        "PlayStation or Xbox. Steam mode adds the Steam game-server flags.",
        ["required", "string", "in:Steam,Crossplay,PlayStation,Xbox"]),
    var("Query Port", "QUERY_PORT", "27165",
        "SECOND allocation, required. Steam query port (-QueryPort). Default 27165.",
        ["required", "integer", "between:1024,65535"]),
    var("Ping Port", "PING_PORT", "27265",
        "THIRD allocation, required. Ping port (-PingPort). Default 27265.",
        ["required", "integer", "between:1024,65535"]),
    var("Server FPS Cap", "SERVER_FPS_CAP", "60", "Server tick cap (-ServerFpsCap), 1-1000. Default 60.",
        ["required", "integer", "between:1,1000"]),
    var("Workshop Mods", "WORKSHOP_MODS", "",
        "Steam Workshop item ids, separated by commas or spaces, IN LOAD ORDER (first loads first). Each start "
        "tries to download/update them with SteamCMD (anonymous login, which cannot download Bellwright Workshop "
        "items: copy them by hand into workshop/steamapps/workshop/content/1812450/<id> and set Update Mods On "
        "Start to 0, see the README), copies them into ServerData/Mods/<folderName> and writes "
        "Saved/Config/modloadorder.json, the same way Donkey Crew's Server Manager does. Workshop mods removed from "
        "this list are deleted; mods you upload yourself into ServerData/Mods (no steamId) are kept.",
        ["nullable", "string", "max:2000", "regex:/^[0-9,;\\s]*$/"]),
    var("Update Mods On Start", "MOD_AUTO_UPDATE", "1",
        "1 = try to download/update the Workshop mods at every start (needs a Steam login that owns Bellwright; "
        "anonymous fails). 0 = use the copies already in workshop/steamapps/workshop/content/1812450.",
        ["required", "boolean"]),
    var("Stop Countdown", "STOP_COUNTDOWN", "30",
        "Seconds of in-game countdown before Stop shuts the server down, only when players are online. 0 = none.",
        ["required", "integer", "between:0,600"]),
    var("Net Revision", "NET_REVISION", "",
        "Optional network revision override (-NetRevision). Leave empty unless a game update tells you to.",
        ["nullable", "integer"]),
    var("Extra Arguments", "EXTRA_ARGS", "", "Extra command-line arguments added at the end.",
        ["nullable", "string", "max:256", "not_regex:/[\"%^&\\x7C<>]/"]),
    var("Auto Update", "AUTO_UPDATE", "1",
        "Update the server files at every start (the yolks wine image runs SteamCMD before the server).",
        ["boolean"]),
    var("Steam Branch", "SRCDS_BETAID", "", "Steam branch, e.g. preview. Empty = public.",
        ["nullable", "string", "max:64"]),
    var("Steam Branch Password", "SRCDS_BETAPASS", "", "Password for a protected Steam branch.",
        ["nullable", "string", "max:64"]),
    var("App ID", "SRCDS_APPID", "4664430", "Bellwright dedicated server Steam app id. Do not edit.",
        ["required", "string", "in:4664430"], viewable=False, editable=False),
    var("Windows Install", "WINDOWS_INSTALL", "1",
        "Forces SteamCMD to pull the Windows depot (the server is Windows-only). Must stay 1.",
        ["required", "in:1"], viewable=False, editable=False),
    var("WINEARCH", "WINEARCH", "win64", "64-bit Wine prefix.", ["required", "string", "in:win64"],
        viewable=False, editable=False),
    var("WINEDEBUG", "WINEDEBUG", "-all", "Wine log verbosity. Set to +loaddll or err+all when debugging.",
        ["required", "string", "max:32"], viewable=False, editable=False),
    var("WINETRICKS_RUN", "WINETRICKS_RUN", "vcrun2022",
        "Components the wine image installs into the prefix at boot (MSVC runtimes for the Unreal server).",
        ["nullable", "string", "max:64"], viewable=False, editable=False),
]

# World settings, exactly as the game reports them (settings_get on game 6, 2026-12-07): name, label, kind,
# default, and options or min/max. Each becomes an egg variable BW_<NAME>; the helper applies them at every start.
LMH = ["Low", "Medium", "High"]
STRENGTH = ["Easy", "Medium", "Hard", "VeryHard", "Impossible"]
SETTINGS = [
    ("raids_enabled", "Raids enabled", "bool", True, None),
    ("raids_on_outposts_enabled", "Raids on outposts enabled", "bool", True, None),
    ("raid_frequency", "Raid frequency", "enum", "Medium", LMH),
    ("raid_strength", "Raid strength", "enum", "Medium", STRENGTH),
    ("brigands_raid_frequency", "Brigands reclamation party frequency", "enum", "Medium", LMH),
    ("brigands_raid_strength", "Brigands reclamation party strength", "enum", "Medium", STRENGTH),
    ("bandits_migration_frequency", "Bandits migration frequency", "enum", "Medium", ["None"] + LMH),
    ("bandit_patrols_frequency", "Bandit patrols frequency", "enum", "Medium", LMH),
    ("bandit_patrols_strength", "Bandit patrols strength", "enum", "Medium", LMH),
    ("multiple_threats_enabled", "Multiple threats at once", "bool", False, None),
    ("food_spoilage_speed", "Food spoilage speed", "number", 1, (0.25, 2)),
    ("hunger_speed", "Hunger speed", "number", 1, (0.25, 2)),
    ("equipment_breaking_speed", "Equipment breaking speed", "number", 1, (0.25, 2)),
    ("skills_learning_speed", "Skill learning speed", "number", 1, (0.5, 2)),
    ("melee_damage", "Melee damage", "number", 1, (0.25, 4)),
    ("ranged_damage", "Ranged damage", "number", 1, (0.25, 4)),
    ("weapon_requirements_enabled", "Weapon skill requirements", "bool", True, None),
    ("armor_requirements_enabled", "Armor skill requirements", "bool", True, None),
    ("fishing_difficulty_preset", "Fishing difficulty preset", "enum", "Medium", ["Easy", "Medium", "Hard", "VeryHard"]),
    ("show_dialogue_choice_effects", "Show dialogue choice effects", "bool", True, None),
    ("village_needs", "Village needs", "number", 1, (0.25, 2)),
    ("village_needs_prosperity_reward", "Village needs prosperity reward", "number", 1, (0.5, 2)),
    ("village_needs_prosperity_penalty", "Village needs prosperity penalty", "number", 1, (0.25, 2)),
]
APPLIED = "Applied to the world at every start (once it has loaded) through the game's admin channel."


def fmt(n):
    return str(int(n)) if float(n).is_integer() else str(n)


for key, label, kind, default, extra in SETTINGS:
    env = "BW_" + key.upper()
    if kind == "bool":
        variables.append(var(f"World: {label}", env, "1" if default else "0",
                             f"{label}: on (1) or off (0). Game default: {'on' if default else 'off'}. {APPLIED}",
                             ["required", "boolean"]))
    elif kind == "enum":
        variables.append(var(f"World: {label}", env, default,
                             f"{label}: {', '.join(extra)}. Game default: {default}. {APPLIED}",
                             ["required", "string", "in:" + ",".join(extra)]))
    else:
        lo, hi = extra
        # No between/min/max rule: Pelican 1.0 refuses decimals like 0.8 under "numeric|between:0.25,2" (issue #1).
        # The helper checks the range against the game's own limits at start and skips (and logs) a value outside it.
        variables.append(var(f"World: {label}", env, fmt(default),
                             f"{label}, a multiplier from {fmt(lo)} to {fmt(hi)} (1 = normal; decimals such as 0.8 "
                             f"are fine). Game default: {fmt(default)}. A value outside {fmt(lo)}-{fmt(hi)} is skipped "
                             f"at start and noted in the console. {APPLIED}",
                             ["required", "numeric"]))

egg = {
    "_comment": "DO NOT EDIT: FILE GENERATED AUTOMATICALLY BY PANEL",
    "meta": {"version": "PLCN_v3", "update_url": None},
    "exported_at": datetime.datetime.now(datetime.timezone.utc).replace(microsecond=0).isoformat(),
    "name": "Bellwright (Wine, mods)",
    "author": "222327765+lilldaddyyy@users.noreply.github.com",
    "uuid": "6f1d3b52-8a47-4c1e-9b0e-2d5a7c8e4b13",
    "description": (
        "Bellwright dedicated server (Steam app 4664430, Windows-only) running under Wine. The launch line, ports, "
        "mod layout and admin channel are taken from Donkey Crew's own Bellwright Server Manager. Workshop mods are "
        "kept in load order from one variable; Stop saves the world and shuts down through the game's admin channel "
        "(with an in-game countdown when players are online; an empty, paused server is saved and then stopped). "
        "Console commands: stop, save, say <text>, status. The game's 23 world settings (raids, bandits, hunger, "
        "damage, village needs...) are egg variables, applied to the world at every start. "
        "Needs 3 allocations: game port (primary, default 7850), Query Port (27165), Ping Port (27265)."
    ),
    "icon": None,
    "tags": [],
    "features": [],
    "docker_images": {
        "Wine Staging (recommended)": "ghcr.io/parkervcp/yolks:wine_staging",
        "Wine latest": "ghcr.io/parkervcp/yolks:wine_latest",
        "Wine 10 (pinned, Debian 12)": "ghcr.io/parkervcp/yolks:wine_10",
        "Wine 11": "ghcr.io/parkervcp/yolks:wine_11",
    },
    "file_denylist": [],
    "startup_commands": {"Default": STARTUP},
    "config": {
        "files": "{}",
        "startup": json.dumps({"done": "Bellwright server is ready"}, indent=4),
        "logs": "{}",
        "stop": "stop",
    },
    "scripts": {
        "installation": {
            "script": install,
            "container": "ghcr.io/parkervcp/installers:debian",
            "entrypoint": "bash",
        }
    },
    "variables": variables,
}

# Pterodactyl twin (PTDL_v2): one startup string, rules as a pipe-separated string (hence no "|" inside any regex).
for v in variables:
    for r in v["rules"]:
        assert "|" not in r, f"{v['env_variable']}: a rule contains |, which breaks the PTDL_v2 rule string"
ptdl = {
    "_comment": egg["_comment"],
    "meta": {"version": "PTDL_v2", "update_url": None},
    "exported_at": egg["exported_at"],
    "name": egg["name"],
    "author": egg["author"],
    "description": egg["description"],
    "features": None,
    "docker_images": egg["docker_images"],
    "file_denylist": [],
    "startup": STARTUP,
    "config": egg["config"],
    "scripts": egg["scripts"],
    "variables": [{**{k: v[k] for k in ("name", "description", "env_variable", "default_value",
                                         "user_viewable", "user_editable")},
                   "rules": "|".join(v["rules"]), "field_type": "text"} for v in variables],
}

for path, data in ((OUT, egg), (OUT_PTDL, ptdl)):
    with open(path, "w", encoding="utf-8") as f:
        json.dump(data, f, indent=4)
        f.write("\n")
    print(f"wrote {os.path.normpath(path)} ({os.path.getsize(path)} bytes, {len(variables)} variables)")
