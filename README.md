# Bellwright Dedicated Server Egg

A server egg that runs the [Bellwright](https://store.steampowered.com/app/1812450/) dedicated server on Linux through
the [Pelican](https://pelican.dev) or [Pterodactyl](https://pterodactyl.io) game panel.

The dedicated server (Steam app `4664430`) is a Windows program, so the egg runs it under Wine. The launch line, port
layout, mod folders and admin commands follow Donkey Crew's own Bellwright Server Manager.

> This is an unofficial community project. It is not made or endorsed by Donkey Crew, and it contains no game files.
> The server is downloaded from Steam during installation.

## Features

- **Simple install.** SteamCMD downloads the server with an anonymous login. No Steam account is needed.
- **Crossplay by default.** Steam, Crossplay, PlayStation and Xbox modes can be chosen in the panel.
- **World settings in the panel.** All 23 settings the game exposes (raids, bandits, hunger, damage, village needs and
  more) are panel options, applied each time the server starts.
- **Safe stop.** The Stop button warns players, runs the in-game countdown, saves the world and then shuts down.
- **Console commands.** `status`, `save`, `say <message>` and `stop`.
- **Workshop mods.** Mods are installed in the load order you set. See [Workshop mods](#workshop-mods) for a current
  limitation.
- **Reinstall keeps your world.** Saves, config and mods live in `ServerData/`, which a reinstall does not touch.

## Files

| File | Use |
| --- | --- |
| `egg-bellwright-wine.json` | Pelican egg (`PLCN_v3`) |
| `egg-bellwright-wine-pterodactyl.json` | The same egg for Pterodactyl (`PTDL_v2`) |
| `source/` | The scripts the eggs are built from |

## Installation

1. Import the egg file for your panel.
2. Create a server with **three UDP allocations**:

   | Port | Default | Where to set it |
   | --- | --- | --- |
   | Game | 7850 | Primary allocation |
   | Query | 27165 | **Query Port** variable |
   | Ping | 27265 | **Ping Port** variable |

3. Set the server name and, if you want one, a join password.
4. Start the server. It is ready when the console prints `Bellwright server is ready`.

The default image is `ghcr.io/parkervcp/yolks:wine_staging`. Allow about 6 GB for the download. In testing, an idle
server used about 2 GB of memory and started in 75 to 100 seconds.

## Configuration

| Group | Options |
| --- | --- |
| Server | Name, password, maximum players (1 to 64), save file, platform mode, FPS cap |
| Network | Query port, ping port, network revision |
| Updates | Update on start, Steam branch and branch password |
| Mods | Workshop mod ids, update mods on start |
| Shutdown | Stop countdown in seconds |
| World | 23 settings named `World: ...` |

The game stores world settings in the save file. The egg compares them with the panel at every start and sends only the
ones that differ, so **the panel's values always win**. Each change is logged, for example
`setting hunger_speed: 1 -> 0.75`. A value outside the game's limits is logged and skipped.

## Workshop mods

SteamCMD's anonymous login cannot download Bellwright Workshop items. It reports
`No workshop depot defined, skipping non-legacy item`. Until that changes, copy the mods in by hand:

1. Subscribe to the mods on a PC that owns Bellwright.
2. Copy each numbered folder from `steamapps\workshop\content\1812450\` on that PC to
   `workshop/steamapps/workshop/content/1812450/` on the server. Keep the folder names.
3. List the ids in **Workshop Mods**, in load order.
4. Set **Update Mods On Start** to `0`.

In our test, an Xbox player could join a modded Crossplay server after a "missing recommended mods" warning, but the two
mods we tried had no effect for that player.

## How it works

- **Start:** the script installs the listed mods, builds the same command line as the Server Manager and runs the server
  under Wine. The game log is shown in the panel console.
- **Admin channel:** the egg uses the game's local admin channel on `127.0.0.1`. A new random secret is made at each
  start and passed through the environment, so it never appears on the command line. The join password is passed the
  same way.
- **Stop:** the script saves the world before it asks the server to shut down. A server with no players can pause and
  ignore the shutdown request, so after 20 seconds the script stops Wine itself.

## Test status

Tested on 7 and 8 December 2026 with Pelican and Wings on Debian 13, using Wine 11.21 Staging.

| Test | Result |
| --- | --- |
| Anonymous install of app `4664430` | Passed |
| Start under Wine, and `status` from the console | Passed |
| Crossplay server listed in the in-game browser and found from an Xbox client | Passed |
| `say` message seen by a player in game | Passed |
| Stop with a player online: warning, 30-second countdown, save, clean exit | Passed |
| World settings changed, saved and reapplied after a restart | Passed |
| Workshop mods copied in by hand | Passed, with the same folder layout on a second test server |
| Workshop download with an anonymous login | Fails, see [Workshop mods](#workshop-mods) |
| Stop on an empty server, and stop by signal | Passed against a simulated server only |
| Pterodactyl import | Not tested yet |
| PlayStation-only and Xbox-only modes | Not tested yet |
| Workshop download with a Steam account that owns the game | Not supported by the start script, not tested |

## Notes for the Bellwright developers

Three things we ran into that may be useful to you:

1. Workshop items cannot be downloaded by an anonymous SteamCMD login, which is how most hosting panels fetch mods.
2. A dedicated server with no players can pause and not act on the admin channel's `shutdown` command.
3. There is no Linux build of the dedicated server. Wine works, but a native build would make hosting simpler.

Corrections are welcome, especially where the egg differs from how the Server Manager is meant to behave.

## Building from source

Edit the scripts in `source/`, not the JSON files, then run:

```bash
python3 source/build-egg.py
```

This rebuilds both egg files. It needs Python 3 and no other packages.

## Troubleshooting

- **Xbox players see no dedicated servers:** on the Xbox account, allow "You can join cross-network play" under
  Privacy & online safety → Xbox privacy → Communication & multiplayer.
- **No server executable after installation:** check the install log for SteamCMD errors, then reinstall.

## Credits

- Bellwright is developed by Donkey Crew. All game names and trademarks belong to their owners.
- The Wine and installer images come from the Pterodactyl community's
  [yolks](https://github.com/parkervcp/yolks) project.

## License

The egg and its scripts are released under the [MIT License](LICENSE). The license does not cover Bellwright itself.
