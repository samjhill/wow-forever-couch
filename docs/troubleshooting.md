# Troubleshooting

## Battle.net / Forever

- `Battle.net.exe not found` → run `./scripts/install-battlenet-desktop.sh` from **Desktop Mode**. Launch also restores the stub from `.battle.net/.extract/Battle.net.exe` or a leftover `temp_*.exe` after an interrupted Battle.net update.
- Steam game view starts WoW Forever and immediately returns to the library → Battle.net’s self-update deleted `Battle.net.exe` (and may have left a partial `Battle.net.NNNNN` folder). Restore a complete launcher payload, then relaunch. Do not force Steam Proton on the shortcut.
- Sign-in window is black on Steam Deck Desktop → `./scripts/launch-battlenet-proton.sh` switches Qt to software rendering and turns hardware acceleration off in `Battle.net.config`. Relaunch from Desktop Mode (a window started over SSH is killed when that session closes).
- Forever missing AddOns folder → launch Forever once from Battle.net first.
- Gaming Mode shortcut fails → confirm the non-Steam entry points at `scripts/launch-battlenet-lutris.sh`, Steam Input on, Steam Proton **not** forced.

## Graphics / audio (NVIDIA + Proton)

Symptoms: occasional horizontal lines / frame slices, hitching, crackly HDMI audio.

Observed on the couch host (2026-11-04): Forever on **D3D12/vkd3d** under **Plasma Wayland**, `graphicsQuality` 4, RTX 4060 Ti idle-ish while an **i5-6500 (4c/4t)** sat near load average 8+. That pairing produces compositor tears and audio underruns more than GPU faults.

Mitigations (repo defaults):

```bash
./scripts/pin-forever-graphics.sh   # GxApi D3D11, vsync on, maxFPS 60; quality 3 once
# launch-battlenet-proton.sh runs the pin automatically and sets:
#   DXVK_FRAME_RATE=60  __GL_VRR_ALLOWED=0  PULSE_LATENCY_MSEC=60
```

Then **fully quit** Battle.net/Forever and relaunch so `Config.wtf` reloads.

Also:

- Prefer **Gaming Mode** for play (`steamos-session-select gamescope`); Desktop Mode is fine for installs/CurseForge.
- TV: enable Game Mode; disable motion smoothing / “game motion” enhancers.
- Raise quality later in-game if the CPU stays under ~70%; re-pin quality with `FOREVER_GRAPHICS_FORCE=1 ./scripts/pin-forever-graphics.sh` only when you want the script to overwrite the tier again.
- Dual `Wow.exe` audio clients on HDMI are normal (launcher helper + game); crackle usually tracks CPU hitching, not a second sound device.

## Addons

- Addons missing in-game → character select → AddOns list; run `./scripts/enable-forever-addons.sh` after `WTF/Account` exists.
- Spoken silent → enable Spoken, `Spoken_Quests`, and the English audio packs (`SpokenQuestsAudioAlliance`, `Horde`, `Shared`, `Gossip`). `/sp options`.
- Double speech → turn off Immersion TTS (`./scripts/pin-voiceover-prefs.sh`). Leave Lore Forever **Speak quest dialogue** off.
- Duplicate quest UI → Spoken’s narrator window is on as well as Immersion. Run `./scripts/pin-voiceover-prefs.sh` (Voice Only) or `/sp options` → Narrator Style → **Voice Only**. Immersion draws the dialogue; Spoken plays the audio.

## Dictation

- No capture / only “you” → Bose was on **A2DP** (music, no mic). Dictation switches to **Headset (HFP)** for the record then restores A2DP. `prefer-mic-source.sh` must print `bluez_input…`, not `*.monitor`.
- Silent capture aborted → mic muted or wrong source (Whisper won’t hallucinate into chat).
- Hold R3 to talk, release to send; presses during Whisper/inject are ignored (`busy skip` in `journalctl --user -u wow-dictate-daemon`).
- No start ding on Bose → beeps now target `bluez_output` (default sink is often HDMI). Ding plays after HFP switch. `systemctl --user restart wow-dictate-daemon` if R3 stopped firing after a Steam Input change.
- Dictation feels slow → defaults use **tiny.en**, hold-to-talk, 16 kHz capture, deferred A2DP restore. For max accuracy: `WHISPER_MODEL=$HOME/.local/share/whisper/ggml-base.en.bin`.
- FPS dip while dictating → Whisper is `nice`’d (2 threads); Bose HFP switch hitch only on the first press after A2DP.
- `ydotoold socket missing` → `./scripts/install-user-services.sh`.
- Types but not into WoW → Forever must be focused; test under the same session you play (Gaming Mode vs Desktop).
- Inject opens Escape game menu → fixed: inject no longer sends Esc (Escape opens the game menu). Update `inject-wow-chat.sh` / restart not needed (script is read each fire).
- Want preview before send → `DICTATE_SEND_MODE=draft` (bind again to send).
- Garbage capture → speak after the start beep while holding; `DICTATE_NO_SEND=1` while tuning.
- Wrong chat channel → `/cdr status`; `/cdr say|party|raid` or `DICTATE_CHANNEL=...` override; ensure CouchDictateRoute is enabled.

## Controller

- Controller bars missing → enable Blizzard’s controller UI in the game options. ConsolePort stays disabled.
- Menu/Start (☰) flips crosshair ↔ mouse instead of the game menu → `./scripts/pin-forever-graphics.sh` sets `GamePadCursorAutoEnable` off. Quit Forever fully, then relaunch. See [`controller-bindings.md`](controller-bindings.md).
- Dictate bind does nothing → Steam Controller: left grip → Insert; Xbox: **R3 → Insert** ([`forever-xbox-r3-insert.md`](../config/steam-input/forever-xbox-r3-insert.md)). Ensure `wow-dictate-daemon.service` is active (`systemctl --user restart wow-dictate-daemon`).
- Xbox R3 click is silent and the daemon never logs `dictate hold` → the Bluetooth pad (`045e:02e0`) is on `hid-microsoft`, which reports right-stick click as `BTN_TR2` (button bit 9) instead of `BTN_THUMBR`. `wow-xbox-r3-watch.service` reads that bit from hidraw and writes the dictate FIFO. `journalctl --user -u wow-xbox-r3-watch` should show `R3 start` while the stick is held.
