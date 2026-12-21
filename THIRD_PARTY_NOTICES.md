# Third-party notices

The original Lua and Python source in this package is licensed under GPL-3.0.
Complete source, import tools, original data and license text accompany the package.

## FAT

Public frame data and game details from [D4RKONION/FAT](https://github.com/D4RKONION/FAT),
snapshot `33cda6dabcd56ee751f0e75e7ac477e073486e04`, GPL-3.0.
Original files and license are in `data/vendor/FAT/`; generated offline reference is
`reframework/data/FootworkCoach/move_reference.json`. FAT is visibly credited in the UI.
No data source endorsement or accuracy guarantee is implied.

## Noto CJK

Unmodified Noto Sans CJK SC Regular from [notofonts/noto-cjk](https://github.com/notofonts/noto-cjk).
The original font's copyright metadata and SIL Open Font License 1.1 are retained.
The adjacent `FootworkCoach-NotoSansCJKsc-LICENSE.txt` contains the license.
`data/font-provenance.json` records the source URL and local SHA-256 for reproducibility.
Only the loaded glyph ranges are restricted; the font binary itself is unmodified.

## API references

Game field/mode references were checked against
[REFramework SF6Utility](https://github.com/praydog/REFramework/tree/master/src/mods) and
[SF6_Tools](https://github.com/Wael3rd/SF6_Tools), tree
`c7c72b6eef0c402d91158732818de7e4106a1975`.
Lua API documentation: [REFramework book](https://cursey.github.io/reframework-book/).
These are public interface references, not game-version certification.
For attribution of the SF6_Tools field references, its MIT notice is included in
`data/vendor/SF6_Tools-LICENSE` (Copyright 2026 Wael Hadjmouldi).
No REFramework DLL, proprietary game assets, or third-party Mod binary is bundled.

## SF6_Tools (MIT)

Copyright (c) 2026 Wael Hadjmouldi. MIT license text is retained in
`data/vendor/SF6_Tools-LICENSE` and the runtime data directory.
The HID masks, `nBattle.cPlayer.pl_input_sub` input-field interface and native
shortcut-setting field layout were adapted/referenced from `Training_Hotkeys.lua`,
`SharedHooks.lua`, and `guide/lua/func/NativeShortcuts.lua` at revision
`c7c72b6eef0c402d91158732818de7e4106a1975` of
[Wael3rd/SF6_Tools](https://github.com/Wael3rd/SF6_Tools).
`command_candidates.json` is a reduced derivative of its 31 command-display
catalogs; source paths, URLs and original SHA-256 values are recorded in
`data/research/command-catalog-provenance.json`. They are source candidates,
not locally validated action graphs, matchup counters or executable macros.
The native Option menu/dialog implementation in
`reframework/autorun/FootworkCoach/vendor/native_options.lua` is adapted from
`guide/lua/func/NativeOptions.lua` at that same revision. An unmodified source copy
is retained in `data/vendor/SF6_Tools/NativeOptions.lua`; its hash and adaptation
scope are recorded in `data/research/native-adapter-provenance.json`.
Adaptations include a private factory, local-mode and lifecycle guards, an owned
pause lease, LuaJIT-compatible operations, dynamic descriptions, queued teardown,
and removal of other-Mod cleanup and unpause-to-fade behavior.
No whole upstream autorun script, DLL or live-mode bypass is included.

## Native rewind and replay menu interface references

The native rewind signatures were referenced from the public TDB71 interface dump
in [type9/sf6-web-bridge](https://github.com/type9/sf6-web-bridge/blob/6920435af9995c7eab1f0e7ac792b4f5a1bc62f2/docs/dumps/2026-10-19-tdb71/managers-from-my-replays.md).
No implementation from that project is copied. Signature availability does not
certify frame-argument semantics, active history, or exact state restoration.
Public replay menu interface facts (`OnDecideItem`, watch/Hijack menu slots, and
the GUI controller lookup) were referenced from
[ZGako/SF6-Plugin-Core](https://github.com/ZGako/SF6-Plugin-Core).
No code from that project is copied or bundled. Player-specific enum aliases and
live takeover getters in this package are conditional metadata probes, not
confirmed target-game signatures or an upstream guarantee of compatibility.

## LabMonsterCapture (MIT)

Copyright (c) 2026 blackinferno. MIT text is retained in
`data/vendor/LabMonsterCapture-LICENSE` and the runtime data directory.
The collision rectangle field layout and limited strike/hurt classification in
`geometry.lua`, and additional read-only telemetry references in `adapter.lua`,
were adapted/referenced from [blackinferno/LabMonsterCapture](https://github.com/blackinferno/LabMonsterCapture)
`LabMonsterCapture.lua`, revision `be9a86f9037b4ee14d28e0036ec45bbdc4802871`.
This implementation retains exact rectangles rather than union bounds.
Its replay-batch, keyboard control and other automation are not included.

## Live lesson observer interface references

The public field names `gBattle.Work.Global_work` / `owner_add` were consulted in
[WistfulHopes/SF6Mods info_display.lua](https://github.com/WistfulHopes/SF6Mods/blob/main/info_display.lua).
Only interface facts were consulted; no implementation from that file is copied or bundled.
Training selection `PlayerDatas.InputType` was independently cross-checked in the
public WSenesi game adapter. Its implementation is not copied or bundled.
The new UI uses documented [REFramework ImGui APIs](https://cursey.github.io/reframework-book/api/imgui.html).
Availability and semantics of these probes still require the current target game's acceptance checks.
