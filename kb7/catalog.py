"""Catalog of the tiles Swarm II can place on the touchscreen.

Each tile is placed with report 0x35 (see kb7.screen.encode_cell_mode) using a
firmware tile *type* and a *tile id*. The pairs below were read out of Swarm II's
own app table, and the ones marked in the docs were checked against USB captures.

`app_id` is Swarm II's internal number for the tile. It is not sent to the
keyboard; it is listed so code that talks to Swarm II-style configs can map it.

`live` means Swarm II pushes values to the tile while it is shown (see
KB7.push_widget_values). On Linux nothing pushes values for you: if you place a
CS2, OBS, Discord or Streamlabs tile, your own program sends its values.

`size` is the tile footprint on the 3-wide grid: "1x1", "2x1" or "3x1".
"""
from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class Tile:
    name: str        # driver name, used with KB7.place_widget()
    group: str       # Swarm II menu group
    label: str       # Swarm II menu label
    app_id: int      # Swarm II app id (not sent to the keyboard)
    type: int        # firmware tile type (0x35 byte 6)
    tile_id: int = 0  # 0x35 byte 8
    size: str = "1x1"
    live: bool = False


def _t(*a, **k):
    return Tile(*a, **k)


TILES: tuple[Tile, ...] = (
    # PC performance (values pushed by the PC, kind 0x0b)
    _t("cpu", "performance", "CPU", 1006, 0x3A, live=True),
    _t("gpu", "performance", "GPU", 1007, 0x38, live=True),
    _t("cpu_temp", "performance", "CPU Temperature", 1008, 0x39, live=True),
    _t("gpu_temp", "performance", "GPU Temperature", 1009, 0x37, live=True),
    _t("ram", "performance", "RAM", 1010, 0x41, live=True),
    # Turtle Beach device control
    _t("dpi_up", "device", "DPI UP", 1011, 0x3F),
    _t("dpi_down", "device", "DPI DOWN", 1012, 0x40),
    # Tools / multimedia
    _t("countdown", "tools", "Count down timer", 1030, 0x46, live=True),
    _t("media", "multimedia", "Media Controls", 1024, 0x45, size="3x1", live=True),
    _t("media_slider", "multimedia", "Media Controls (slider)", 1025, 0x34, size="3x1"),
    _t("system_media", "multimedia", "System Media Controls", 43, 0x14, size="3x1"),
    _t("volume", "multimedia", "Speaker Mute/Unmute", 25, 0x48, live=True),
    # Windows / shortcuts (Swarm II runs these on the PC when tapped)
    _t("gamebar", "windows", "Gamebar", 28, 0x15),
    _t("record_last_30s", "windows", "RecordLast30s", 1013, 0x16),
    _t("gamebar_screenshot", "windows", "GameBarScreenShot", 27, 0x17),
    _t("emoji", "shortcuts", "Emoji", 31, 0x18),
    _t("copy", "shortcuts", "Copy", 32, 0x19),
    _t("paste", "shortcuts", "Paste", 33, 0x1A),
    _t("browser", "shortcuts", "LaunchBrowser", 34, 0x1B),
    _t("browser_back", "shortcuts", "BrowserBack", 35, 0x1C),
    _t("browser_forward", "shortcuts", "BrowserForward", 36, 0x1D),
    _t("calculator", "shortcuts", "Calculator", 37, 0x1E),
    _t("undo", "shortcuts", "Undo", 38, 0x1F),
    _t("redo", "shortcuts", "Redo", 39, 0x20),
    _t("lock_pc", "windows", "LockPC", 29, 0x3B),
    _t("shutdown", "windows", "Shutdown", 30, 0x3C),
    _t("screenshot", "shortcuts", "ScreenShot", 26, 0x3E),
    _t("cut", "shortcuts", "Cut", 41, 0x47),
    # PC-side functions on the custom tile type (5); remap is kb7.screen
    _t("hotkey", "functions", "Hot Keys", 1000, 0x05, 1),
    _t("macro", "functions", "Macro", 1028, 0x05, 2),
    _t("launch_file", "functions", "LaunchFile", 1004, 0x05, 3),
    _t("launch_folder", "functions", "LaunchFolder", 1005, 0x05, 4),
    _t("open_website", "functions", "Open Website", 1002, 0x05, 5),
    _t("open_app", "functions", "Open App", 1003, 0x05, 6),
    # Third-party: Steam
    _t("steam", "steam", "Steam", 3600, 0x42),
    # Third-party: Counter-Strike 2 (live, from CS2 game-state data)
    _t("cs2_played", "cs2", "Played", 3100, 0x3D, 0, live=True),
    _t("cs2_rounds_won", "cs2", "RoundsWon", 3101, 0x3D, 1, live=True),
    _t("cs2_rounds_lost", "cs2", "RoundsLost", 3102, 0x3D, 2, live=True),
    _t("cs2_health", "cs2", "Health", 3104, 0x3D, 3, live=True),
    _t("cs2_armour", "cs2", "Armour", 3105, 0x3D, 5, live=True),
    _t("cs2_equipped", "cs2", "Equipped", 3106, 0x3D, 7, live=True),
    _t("cs2_kda", "cs2", "KDA", 3107, 0x3D, 8, live=True),
    _t("cs2_ammo", "cs2", "Ammo", 3109, 0x3D, 10, live=True),
    # Third-party: OBS (Swarm II talks to OBS over obs-websocket)
    _t("obs", "obs", "Launch OBS", 3400, 0x4B),
    _t("obs_stream", "obs", "Stream", 3401, 0x43, 0, live=True),
    _t("obs_pause_record", "obs", "Pause Record", 3403, 0x43, 1, live=True),
    _t("obs_record", "obs", "Record", 3402, 0x43, 2, live=True),
    _t("obs_filter", "obs", "Filter", 3409, 0x43, 3),
    _t("obs_profile", "obs", "Profile", 3405, 0x43, 4),
    _t("obs_3410", "obs", "(unlisted 3410)", 3410, 0x43, 5),
    _t("obs_scene", "obs", "Scene", 3404, 0x43, 6),
    _t("obs_screenshot", "obs", "ScreenShot", 3407, 0x43, 7),
    _t("obs_studio_mode", "obs", "Studio Mode", 3406, 0x43, 9, live=True),
    # Third-party: Streamlabs Desktop
    _t("streamlabs_stream", "streamlabs", "Stream", 3501, 0x44, 0, live=True),
    _t("streamlabs_record", "streamlabs", "Record", 3502, 0x44, 1, live=True),
    _t("streamlabs_save_replay", "streamlabs", "Save Replay", 3503, 0x44, 2),
    # Third-party: Discord
    _t("discord_join_leave_voice", "discord", "Discord Join Leave Voice", 3002, 0x36, 1),
    _t("discord_mute_mic", "discord", "Discord Mute Mic", 3003, 0x36, 2),
    _t("discord_mute_audio", "discord", "Discord Mute Audio", 3004, 0x36, 3),
    _t("discord_push_to_talk", "discord", "Discord Push To Talk", 3005, 0x36, 4),
    _t("discord_switch_channels", "discord", "Discord Switch Channels", 3008, 0x36, 8),
)

BY_NAME: dict[str, Tile] = {t.name: t for t in TILES}
BY_APP_ID: dict[int, Tile] = {t.app_id: t for t in TILES}

# Swarm II menu entries whose firmware type is not known yet:
# Discord launcher 3000, CS2 Headshot 3103 / Weapons 3108 / Armour Display 3110,
# OBS Share Screen 3408, media scrub bar 1026 / cycle 1027, Mouse/Headset Battery
# 1014/1016, Word/Excel 1018/1019, Mute Mic 1021, polling rate 1022, and the
# onboard setting tiles (sliders 44/45, Reactap 46, LED 49, timeout 50).

# Icon index for the CS2 "Equipped" tile, in Swarm II's order. Unverified on
# hardware: the value pushed to that tile is expected to be an index here.
CS2_WEAPONS: tuple[str, ...] = (
    "ak47", "aug", "awp", "bayonet", "bowie", "butterfly", "classic", "cz75",
    "decoy", "defkit", "deserteagle", "dualberettas", "falchion", "famas", "fb",
    "flip", "fn", "g3sg1", "galilar", "glock18", "gut", "hegrenade", "huntsman",
    "inc", "karambit", "kukri", "kv", "kvh", "m4a4", "m4a4s", "m9bayonet", "m249",
    "mac10", "mag7", "molotov", "mp5s0", "mp7", "mp9", "navaja", "negev", "nomad",
    "nova", "nvg", "p90", "p250", "paracord", "ppbizon", "r8", "sawedoff", "scar",
    "sg553", "shadowdaggers", "skeleton", "smoke", "ssg08", "stiletto", "survival",
    "talon", "ts", "ump45", "ursus", "usps", "xm1014", "zeusx27", "czauto",
    "helmet", "p2000",
)


def lookup(widget) -> tuple[int, int]:
    """(type, tile_id) for a tile name, a Tile, an app id, a bare type, or a pair."""
    if isinstance(widget, Tile):
        return widget.type, widget.tile_id
    if isinstance(widget, str):
        try:
            t = BY_NAME[widget]
        except KeyError:
            raise KeyError(f"unknown tile {widget!r}; see kb7.catalog.TILES") from None
        return t.type, t.tile_id
    if isinstance(widget, tuple):
        return int(widget[0]), int(widget[1])
    if widget >= 1000 and widget in BY_APP_ID:
        t = BY_APP_ID[widget]
        return t.type, t.tile_id
    return int(widget), 0
