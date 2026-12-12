#!/usr/bin/env python3
"""Bellwright on Pelican: helper for the start script.

Subcommands
  port                 print a free TCP port on 127.0.0.1 (for the admin channel)
  secret               print a random admin secret
  mods                 sync Workshop mods into ServerData/Mods and write the load order
  ready                wait until the server answers on the admin channel, then print the ready line
  stop                 graceful stop: chat message + countdown if players are online, save, then shutdown
  save                 ask the server to save the world
  say <text>           broadcast a message to players
  status               print the server status
  settings             apply the world settings from the BW_* egg variables (only those that differ)

Everything here mirrors what Donkey Crew's Bellwright Server Manager does on Windows:
  - mods are copied from steamapps/workshop/content/1812450/<id> into <UserDir>/Mods/<folderName>
    (folderName from the mod's modinfo.json), with "active": true in that modinfo.json;
  - load order lives in <UserDir>/Saved/Config/modloadorder.json as
    {"modLoadOrder": [{"name": <folderName>, "steamId": <id>}, ...]};
  - the admin channel is JSON lines on 127.0.0.1:$MIST_ADMIN_PORT: the client sends
    {"secret": ...}, the server answers {"hello": true, "protocol": n, "build": "..."},
    then requests are {"id": n, "cmd": "...", "args": {...}} and replies carry the same id.
"""
import json
import os
import re
import secrets
import shutil
import socket
import sys
import time

HOME = os.environ.get("BELLWRIGHT_HOME", "/home/container")  # override only for testing
DATA = os.path.join(HOME, "ServerData")
MODS = os.path.join(DATA, "Mods")
STAGING = os.path.join(DATA, "Mods.staging")
ORDER_FILE = os.path.join(DATA, "Saved", "Config", "modloadorder.json")
WORKSHOP = os.path.join(HOME, "workshop", "steamapps", "workshop", "content", "1812450")
INVALID_NAME = re.compile(r'[<>:"/\\|?*\x00-\x1f]')


def log(msg):
    print(f"[bellwright] {msg}", flush=True)


# ---------------------------------------------------------------- JSON files

def read_json(path):
    try:
        with open(path, encoding="utf-8-sig") as f:
            data = json.load(f)
        return data if isinstance(data, dict) else None
    except (OSError, ValueError):
        return None


def write_json(path, data):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(data, f, indent=2)
        f.write("\n")
    os.replace(tmp, path)


def field(obj, name):
    """Case-insensitive lookup, like the manager's JSON reader."""
    for k, v in obj.items():
        if k.lower() == name.lower():
            return v
    return None


def steam_id(info):
    v = field(info, "steamId")
    try:
        return int(v)
    except (TypeError, ValueError):
        return 0


# ---------------------------------------------------------------- mods

def tree_signature(folder):
    """(relative path, size, mtime) of every file except modinfo.json, which we edit."""
    sig = []
    for root, _dirs, files in os.walk(folder):
        for name in files:
            full = os.path.join(root, name)
            rel = os.path.relpath(full, folder)
            if rel.lower() == "modinfo.json":
                continue
            st = os.stat(full)
            sig.append((rel, st.st_size, int(st.st_mtime)))
    return sorted(sig)


def installed_mods():
    """{folderName: steamId} for every folder in Mods that has a readable modinfo.json."""
    found = {}
    if not os.path.isdir(MODS):
        return found
    for name in sorted(os.listdir(MODS)):
        info = read_json(os.path.join(MODS, name, "modinfo.json"))
        if info is not None:
            found[name] = steam_id(info)
    return found


def install_one(item_id):
    """Copy one downloaded Workshop item into Mods. Returns its folder name, or None."""
    src = os.path.join(WORKSHOP, str(item_id))
    info = read_json(os.path.join(src, "modinfo.json"))
    if info is None:
        log(f"mod {item_id}: not downloaded or no readable modinfo.json, skipped")
        return None
    folder = str(field(info, "folderName") or "").strip() or str(item_id)
    if folder in (".", "..") or INVALID_NAME.search(folder) or len(folder) > 120:
        log(f"mod {item_id}: unusable folderName {folder!r} in its modinfo.json, skipped")
        return None
    dest = os.path.join(MODS, folder)
    current = read_json(os.path.join(dest, "modinfo.json"))
    if current is not None and steam_id(current) not in (0, item_id):
        log(f"mod {item_id}: Mods/{folder} already holds another mod ({steam_id(current)}), skipped")
        return None
    title = field(info, "title") or folder
    if current is not None and tree_signature(src) == tree_signature(dest):
        if field(current, "active") is not True:
            current["active"] = True
            write_json(os.path.join(dest, "modinfo.json"), current)
        log(f"mod {item_id} '{title}': up to date in Mods/{folder}")
        return folder
    # Copy into staging, then swap, so a failed copy never leaves a half-written mod.
    new = os.path.join(STAGING, "new")
    old = os.path.join(STAGING, "old")
    shutil.rmtree(STAGING, ignore_errors=True)
    os.makedirs(STAGING)
    shutil.copytree(src, new)
    staged = read_json(os.path.join(new, "modinfo.json")) or {}
    staged["active"] = True
    write_json(os.path.join(new, "modinfo.json"), staged)
    os.makedirs(MODS, exist_ok=True)
    if os.path.isdir(dest):
        os.rename(dest, old)
    os.rename(new, dest)
    shutil.rmtree(STAGING, ignore_errors=True)
    log(f"mod {item_id} '{title}': installed into Mods/{folder}")
    return folder


def cmd_mods(argv):
    raw = os.environ.get("WORKSHOP_MODS", "")
    ids = []
    for tok in re.split(r"[\s,;]+", raw.strip()):
        if not tok:
            continue
        if not tok.isdigit():
            log(f"Workshop Mods: '{tok}' is not a Workshop item id, ignored")
            continue
        if int(tok) not in ids:
            ids.append(int(tok))

    wanted = []  # (folderName, steamId) in the order given
    for item_id in ids:
        folder = install_one(item_id)
        if folder:
            wanted.append((folder, item_id))

    # Workshop mods that are no longer in the list are removed (local mods, steamId 0, are never touched).
    keep_ids = {sid for _f, sid in wanted} | set(ids)  # a listed id whose download failed keeps its old copy
    for folder, sid in installed_mods().items():
        if sid and sid not in keep_ids:
            shutil.rmtree(os.path.join(MODS, folder), ignore_errors=True)
            log(f"mod {sid}: no longer in Workshop Mods, removed Mods/{folder}")

    present = installed_mods()
    by_id = {s: f for f, s in present.items() if s}
    by_id.update({s: f for f, s in wanted})
    # Workshop mods in the order given; one whose download failed this time keeps its old copy and place.
    order = [(by_id[i], i) for i in ids if i in by_id]
    # Local mods: keep their previous order, then any new ones alphabetically.
    previous = read_json(ORDER_FILE) or {}
    prev_list = field(previous, "modLoadOrder") or []
    names = {f for f, _s in order}
    for entry in prev_list if isinstance(prev_list, list) else []:
        if isinstance(entry, dict):
            name = str(field(entry, "name") or "")
            if name in present and present[name] == 0 and name not in names:
                order.append((name, 0))
                names.add(name)
    for name, sid in present.items():
        if name not in names:
            order.append((name, sid))
            names.add(name)

    write_json(ORDER_FILE, {"modLoadOrder": [{"name": f, "steamId": s} for f, s in order]})
    log(f"mods: {len(order)} in load order ({', '.join(f for f, _s in order) or 'none'})")
    return 0


# ---------------------------------------------------------------- admin channel

class Admin:
    def __init__(self, timeout=10.0):
        port = int(os.environ["MIST_ADMIN_PORT"])
        self.sock = socket.create_connection(("127.0.0.1", port), timeout=timeout)
        self.file = self.sock.makefile("rwb")
        self.next_id = 1
        self._send({"secret": os.environ["MIST_ADMIN_SECRET"]})
        hello = self._read()
        if not isinstance(hello, dict) or "hello" not in hello:
            raise RuntimeError("the server did not answer the handshake with hello")
        self.build = hello.get("build")

    def _send(self, obj):
        self.file.write(json.dumps(obj).encode() + b"\n")
        self.file.flush()

    def _read(self):
        line = self.file.readline(1 << 20)
        if not line:
            raise RuntimeError("the server closed the admin connection")
        return json.loads(line)

    def call(self, cmd, args=None):
        req = {"id": self.next_id, "cmd": cmd}
        if args is not None:
            req["args"] = args
        self.next_id += 1
        self._send(req)
        while True:
            msg = self._read()
            if isinstance(msg, dict) and msg.get("id") == req["id"]:
                if msg.get("ok") is False:
                    err = msg.get("error") or {}
                    raise RuntimeError(f"{cmd}: {err.get('message') or err}")
                return msg.get("result") or {}
            # anything else is an event line; ignore it

    def close(self):
        try:
            self.sock.close()
        except OSError:
            pass


def with_admin(fn):
    try:
        admin = Admin()
    except (OSError, RuntimeError, ValueError, KeyError) as e:
        log(f"admin channel unreachable: {e}")
        return 2
    try:
        return fn(admin)
    except (OSError, RuntimeError, ValueError) as e:
        log(f"admin command failed: {e}")
        return 1
    finally:
        admin.close()


def cmd_ready(argv):
    # The engine prints nothing useful to stdout under Wine, so readiness = the admin channel answers
    # and (on builds that report it) the world has loaded.
    while True:
        try:
            admin = Admin(timeout=5)
            try:
                status = admin.call("status")
            finally:
                admin.close()
            ready = status.get("world_ready")
            if ready is None or ready is True:
                print(f"Bellwright server is ready (build {admin.build}, game {status.get('game_version', '?')})",
                      flush=True)
                return 0
        except (OSError, RuntimeError, ValueError, KeyError):
            pass
        time.sleep(5)


STOP_EMPTY = 3  # exit code: world saved, but nobody is online, so the game may be paused and ignore shutdown


def cmd_stop(argv):
    """Countdown (only with players online), then an explicit save, then shutdown.

    Exit 0: shutdown sent with players online; the game saves again and exits by itself.
    Exit 3: nobody online. An empty world pauses and can ignore shutdown, so the caller waits briefly and then
            stops Wine itself; the explicit save before it is what keeps the world.
    Exit 1/2: admin channel failed / unreachable; nothing was saved by us.
    """
    countdown = int(os.environ.get("STOP_COUNTDOWN", "30") or 0)

    def run(admin):
        players = int(admin.call("status").get("players") or 0)
        if players > 0:
            # always tell the players in chat; the countdown is the game's own on-screen timer on top of that
            when = f"in {countdown} seconds" if countdown > 0 else "now"
            message = f"Server is shutting down {when}. The world will be saved."
            try:
                admin.call("broadcast", {"message": message})
            except (OSError, RuntimeError, ValueError) as e:
                log(f"shutdown message failed: {e}")
            log(f"{players} player(s) online, told them: {message}")
            if countdown > 0:
                admin.call("countdown", {"seconds": countdown, "message": "Server is shutting down"})
                time.sleep(countdown)
            players = int(admin.call("status").get("players") or 0)
        try:
            saved = admin.call("saveworld")
            if saved.get("saved"):
                log("world saved")
            else:
                log(f"save before shutdown did not happen {saved.get('reason') or ''}".rstrip())
        except (OSError, RuntimeError, ValueError) as e:
            log(f"save before shutdown failed: {e}")
        try:
            admin.call("shutdown")
            log("shutdown sent")
        except (OSError, RuntimeError, ValueError) as e:
            # the game can close the channel while it shuts down; that is not a failure
            log(f"shutdown: {e}")
        return STOP_EMPTY if players == 0 else 0

    return with_admin(run)


def cmd_save(argv):
    def run(admin):
        r = admin.call("saveworld")
        log(f"save: {'done' if r.get('saved') else 'not saved'} {r.get('reason') or ''}".rstrip())
        return 0
    return with_admin(run)


def cmd_say(argv):
    text = " ".join(argv).strip()
    if not text:
        log("usage: say <message>")
        return 1

    def run(admin):
        admin.call("broadcast", {"message": text})
        log(f"broadcast: {text}")
        return 0
    return with_admin(run)


def cmd_status(argv):
    def run(admin):
        s = admin.call("status")
        log("players {}/{} · up {}s · tick {} ms · memory {} MB · game {} · world ready {}".format(
            s.get("players"), s.get("max_players"), s.get("uptime_s"), s.get("avg_tick_ms"),
            s.get("memory_mb"), s.get("game_version"), s.get("world_ready")))
        return 0
    return with_admin(run)


SETTING_ENV_PREFIX = "BW_"  # egg variable for game setting "raid_strength" is BW_RAID_STRENGTH


def parse_setting(spec, raw):
    """Turn an egg variable's text into the game's value for this setting, or raise ValueError.

    The game describes each setting itself (settings_get): kind bool / enum (options) / number (min, max).
    """
    kind = spec.get("kind")
    text = str(raw).strip()
    if kind == "bool":
        low = text.lower()
        if low in ("1", "true", "yes", "on"):
            return True
        if low in ("0", "false", "no", "off"):
            return False
        raise ValueError(f"'{text}' is not true/false")
    if kind == "enum":
        options = spec.get("options") or []
        for opt in options:
            if str(opt).lower() == text.lower():
                return opt
        raise ValueError(f"'{text}' is not one of {', '.join(map(str, options))}")
    if kind == "number":
        try:
            value = float(text)
        except ValueError:
            raise ValueError(f"'{text}' is not a number") from None
        lo, hi = spec.get("min"), spec.get("max")
        if (lo is not None and value < lo) or (hi is not None and value > hi):
            raise ValueError(f"{text} is outside {lo}-{hi}")
        return int(value) if value.is_integer() else value
    raise ValueError(f"unknown kind '{kind}'")


def same_value(a, b):
    if isinstance(a, bool) or isinstance(b, bool):
        return a is b
    if isinstance(a, (int, float)) and isinstance(b, (int, float)):
        return abs(a - b) < 1e-6
    return a == b


def cmd_settings(argv):
    """Apply the world settings from the egg variables (BW_*) through the admin channel.

    Reads the live settings first and sends only the ones that differ, in one settings_set call shaped like
    Donkey Crew's Server Manager (args = {name: value}). A bad value is logged and skipped; nothing here stops the
    server. Settings without a variable are left alone.
    """
    def run(admin):
        live = admin.call("settings_get").get("settings") or []
        changes, olds, checked = {}, {}, 0
        for spec in live:
            name = spec.get("name")
            raw = os.environ.get(SETTING_ENV_PREFIX + str(name).upper())
            if not name or raw is None or str(raw).strip() == "":
                continue
            checked += 1
            try:
                want = parse_setting(spec, raw)
            except ValueError as e:
                log(f"setting {name}: skipped, {e}")
                continue
            if not same_value(want, spec.get("value")):
                changes[name] = want
                olds[name] = spec.get("value")
        if not changes:
            log(f"settings: nothing to change ({checked} of {len(live)} world settings set in the egg, all as live)")
            return 0
        try:
            admin.call("settings_set", changes)
            applied = changes
        except RuntimeError as e:
            # one bad value can refuse the whole batch: fall back to one at a time
            log(f"settings: batch refused ({e}), applying one at a time")
            applied = {}
            for name, value in changes.items():
                try:
                    admin.call("settings_set", {name: value})
                    applied[name] = value
                except RuntimeError as e1:
                    log(f"setting {name}: refused by the game, {e1}")
        for name, value in applied.items():
            log(f"setting {name}: {json.dumps(olds[name])} -> {json.dumps(value)}")
        # read back, so the log shows what the game really holds
        now = {s.get("name"): s.get("value") for s in admin.call("settings_get").get("settings") or []}
        wrong = [n for n, v in applied.items() if not same_value(now.get(n), v)]
        if wrong:
            log(f"settings: the game did not keep {', '.join(wrong)}")
        return 0

    return with_admin(run)


def cmd_port(argv):
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        print(s.getsockname()[1])
    return 0


def cmd_secret(argv):
    print(secrets.token_hex(24))
    return 0


COMMANDS = {
    "port": cmd_port, "secret": cmd_secret, "mods": cmd_mods, "ready": cmd_ready,
    "stop": cmd_stop, "save": cmd_save, "say": cmd_say, "status": cmd_status, "settings": cmd_settings,
}

if __name__ == "__main__":
    if len(sys.argv) < 2 or sys.argv[1] not in COMMANDS:
        print("usage: bellwright-helper.py " + "|".join(COMMANDS), file=sys.stderr)
        sys.exit(64)
    sys.exit(COMMANDS[sys.argv[1]](sys.argv[2:]))
