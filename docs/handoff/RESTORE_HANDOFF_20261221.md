# Restore / demo handoff — 2026-12-21

Work stopped at the user's request to continue in a new session/model. No package was generated after the latest native restore changes.

## Current Deck state

- Game remains in Training, running normally; final two native source frames were 40735 → 40807.
- Production runtime was stopped and then suspended with the existing QA command. `config.enabled=false`, pause owners empty, input status `script_reset`, no armed demonstration or queued automatic input. Final light sample was 60 FPS.
- Native `IsPause`, `IsSnapShotLoad`, `IsSnapShotLoadNext`, `IsSnapShotLoadedPause` were all false.
- User slots 0..2 remain the original objects, stored battle frames 0, 0, 2331. Native temporary slot index 3 retains frame 34436. Shortcut Save/Load selectors are 2/2 and menu selectors 0/0.
- The remote QA autorun file was renamed to `AAA_FootworkCoachQA.lua.disabled`, so it will not load on the next Reset Scripts. No additional Reset was performed after the final cleanup. The already-loaded QA callback still writes its read-only runtime summary once per second until the next Reset; native/input tracing is disabled. It does not run input plans.
- Root confirmed virtual-pad session 82228 was sent exit and finished with exit_code=0; no virtual-pad PTY remains. The sub-agent could not access that parent-owned session directly.

Final evidence: `.work/steamdeck-v04/native-final-suspended-cleanup.json`.

## Product code / focused tests

Current core files, all under `training-coach/`:

- `reframework/autorun/FootworkCoach/restore.lua`
- `reframework/autorun/FootworkCoach/pause.lua`
- `reframework/autorun/FootworkCoach/lesson_demo.lua`
- `tests/restore_training_slot_spec.lua` (new, native pool/lease contract)
- `tests/restore_spec.lua`
- `tests/pause_spec.lua`
- `tests/lesson_demo_spec.lua`
- `tests/workflow_spec.lua` was adapted by lesson_profiles to the single native temporary slot.
- Root owns runtime/UI/adviser/build and their latest edits; do not overwrite them from an older package.

Last focused run: **147 passed**: pause 21, native training slot 23, restore 34, lesson demo 26, lesson runtime 26, legacy workflow 17. These are unit/integration contracts, not proof of every matchup or VFX path.

The three core Lua files above were SHA-256 compared to Deck and match exactly:

- restore.lua: `8c387564bb78cbfe10479c10d2cf1eee55ee939e976899fb6e72a0150e3cc634`
- pause.lua: `91a4ab8f7c665c91f8dccdc8171c7ad8b7887dde1b186dc8783199c5c1c48cc6`
- lesson_demo.lua: `382d9786e25816bffe04ecdd178641a7bf6c3588159a7974141ee8cbcff64fea`

Root's newest distance-aware adviser/UI/runtime changes had **not** been deployed to Deck. The tested QA cue deliberately says “接口测试：不按距离推荐” / “仅测试输入与原生复原；本题未验证距离、时间或对策”. It is an interface/native restore test, never a distance recommendation test.

## Implemented native Training restore contract

1. Reuse the engine-owned `GameLocalData.LocalStorages` array. If size is 3, append exactly one initialized `LocalSnapShot` at index 3 by installing size 4; retain the original first three objects/indices. Size 4 is reused across Lua resets. Unexpected layouts or aliases are rejected.
2. Save by temporarily selecting shortcut Save slot 3 and calling the complete no-argument `OtherSetting.SaveSnapShot()`. Return the original selector in the same stack. Preserve native `LocalSnapShot.Time` (observed as 0); verify the independent `Work.game.stage_timer` and exact observed fighter/source-frame readback.
3. Load by borrowing shortcut Load slot 3, calling `FuncData.SnapShotLoad(true,true,false,nil)` to request the native loaded-point pause, then calling complete no-argument `OtherSetting.LoadSnapShot()` synchronously. Require native `NextStorage` to be exactly the temporary slot, then return the user's selector immediately.
4. Wait until native `IsSnapShotLoad` / `IsSnapShotLoadNext` finish while the loaded point is still exact. Use native `FuncData.SetPause(true,false,0,false,false)` then `SetPause(false,false,0,false,false)` and rearm the existing owned PauseManager kind-8 lease by false → true in the same stack. No native pause/VFX/animation flags are written.
5. Require another tick with the same exact observed source frame/player state and confirmed pause before reporting verified. A stale PM paused bit cannot certify advancing battle work.
6. Never Dispose an installed native-owned Training slot from Lua stop/reset/anchor eviction. Native battle lifecycle owns its lifetime. A single slot means saving a new point invalidates old anchor metadata.
7. Selector/pause cleanup uses exact local mode/battle/data/array/slot/func identity. Unknown context or transient SDK reads retain cleanup metadata without SDK writes; confirmed online/new scene/invalid object drops stale references without writing new objects. Idle cleanup does zero native reads.

`Pause:rearm(owner)` is Training-only, requires the same manager/address, an existing named owned kind-8 lease and its bit. It does not adopt an external pause or relax ownership checks.

Demo also explicitly rejects `knowledge_only=true` or `feasibility.status` unknown/unavailable even if a plan was accidentally retained. Conditional compiled plans remain attempts and never promote source metadata to verified matchup evidence.

## Real-game evidence

- Native bool A/B: `native-loadedpause-flags-ab.json`: second SnapShotLoad bool true froze source exactly at 2331; false continued advancing. Third bool controls native sound rollback behavior and is kept false.
- Native handoff A/B: `native-loadedpause-owned-handoff.json`: loaded slot3 source 16811 stayed fixed through four readbacks after the native pause → owned PM handoff, and advanced normally after releasing owned PM.
- Six-route complete pipeline: `native-pool-complete-handoff-run.json`: six source recipe demonstrations, six native restores verified, final exact source 34436 and prompt. No `same_observed` relaxation.
- Parent inspected `native-pool-complete-human-shot.png`: first real human RB after the six demos produced a clearly visible Sun Shot ball at frame 33.
- Stop and Reset state logs: `native-pool-complete-after-stop.json`, `native-pool-complete-after-reset.json`; all original user slots/selectors preserved and simulation running.
- Parent inspected `native-pool-complete-after-reset-shot.png`: real RB after stop + Reset produced a clearly visible ball at frame 36; HUD gone and manual play normal.
- Trace-enabled six-demo FPS samples were 56–60; the temporary periodic native trace adds work. Trace-disabled light QA was 58–60 and final suspended 60. Do not generalize trace samples as final release performance acceptance.

These observations cover this Ingrid Sun Shot / Training scenario. They do not prove all VFX, characters, replay takeover snapshots or all matchup counter routes.

## Remaining Reset-window issue — explicitly unfinished

Normal completed-demo stop + Reset is tested and the projectile remains visible. The exact user-reachable `on_script_reset` phase during a still-pending native LoadNext has **not** been measured; no phase probe was added or run after the user asked to stop.

The current native pause cleanup waits for native busy to finish. Ordinary stop continues polling, but shutdown/Reset can remove the old Lua callback. A pending loaded-pause lease could therefore be lost if a real Reset is possible in that window. Establish actual engine callback ordering first; do not claim this is solved or introduce persistence solely on an artificial same-stack shutdown.

Two temporary QA A/B results are available:

- `native-loadedpause-immediate-cancel-ab.json`: immediate `SetPause true → false` while LoadNext was still true did **not** cancel the later loaded pause; source stayed 34436.
- `native-loadedpause-cancel-unpaused-reload-ab.json`: while the same temporary selector was still borrowed, a second native `SnapShotLoad(true,false,false,nil)` + complete `LoadSnapShot()` naturally finished unpaused; source 34436 → 34509 → 34575, loadedpause false. This is **QA only**, not implemented as a product cancel path and not independently projectile-tested after that exact overlapping-load sequence.

Also review cancellation with an unrelated remaining panel pause owner: native SetPause(false) can invalidate actual battle pause while PM bit ownership remains. Preserve/rearm remaining owned pause leases when returning a native pause rather than certifying only its bit.

The temporary QA source is `.work/steamdeck-v04/AAA_FootworkCoachQA.lua`; `native_state_request` supports pause API A/B, `pool_load`, and the QA-only `release_immediately='reload_unpaused'` experiment. Re-enable the disabled Deck autorun file only for deliberate QA; it is excluded from releases.

## Earlier work retained in the workspace

This agent also previously worked on adapter heavy-geometry/object caching and `input_snapshot`, restore cache invalidation, demo asynchronous transition pause, HUD option grouping/record summary and build privacy filtering. Root integrated/deployed those in prior phases. Do not replace current root-owned files with old drafts. Current root status/HANDOFF remains authoritative for the newest distance feature.

Do not describe the old private snapshot Time change as the sole proven root cause of missing projectiles. The old path also used Lua Dispose and incomplete native load flow. The accepted new path uses engine-owned storage and the complete native save/load/pause lifecycle; observed Training projectile checks passed as stated above. Replay restoration remains separately pending real-game acceptance.
