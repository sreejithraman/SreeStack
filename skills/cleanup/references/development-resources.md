# Development resources

## Identify resources

Identify task-owned resources from available conversation and tool results.
Fill gaps using existing logs, handoffs, and current platform state.

For simulator/emulator resources, identify the lifecycle manager first. Use
[Simulator Lifecycle](../../simulator-lifecycle/SKILL.md) for SimLock runs and
their receipts. Keep the ownership reconstruction below for legacy resources
and retained devices; an unmanaged device is not adopted into the disposable
pool just because it appears idle.

## Clean up

Before each action, recheck the task evidence against current identity, use,
and retention. Keep resources needed for user inspection or another consumer.
Preserve uncertain targets and report missing evidence or unavailable tooling;
continue independent cleanup.

- **SimLock devices and installs:** stop and await only this run's consumers,
  export retained evidence, and release its exact lease through the acquiring
  interface. Let SimLock wipe and recycle the device. Inspect status/events for
  completion or failure. Never translate an old receipt, expiry or vanished
  owner into a raw uninstall, shutdown, erase or delete. A replacement lease
  belongs to its new run. Clean this run's disposable host outputs separately
  after their writers exit and current ownership/retention still match.
- **Mac apps and supporting processes:** quit only instances this task launched;
  preserve reused processes. Match the task's app/executable path and process
  identity, including start time or equivalent session identity, immediately
  before stopping. An app name or bundle ID alone is insufficient. Quit apps
  gracefully, preserving unsaved user work, and stop their task-owned servers
  and watchers separately.
- **Unmanaged simulator/emulator installs:** uninstall only task-installed apps and test
  runners with disposable data. Immediately before uninstall, compare the current
  build identity and install evidence against the task evidence. Preserve replaced
  or mismatched installs, or any install whose continued ownership cannot be proved.
  Use exact device and bundle/package IDs:
  `xcrun simctl uninstall <udid> <bundle-id>` or
  `adb -s <serial> uninstall <package-id>`; scope Android removal to the owning
  user when needed. Uninstalling can remove app data; Android's `-k` retains it
  ([adb docs](https://developer.android.com/tools/adb)). Confirm removal by
  re-listing installed apps on kept devices. A separate uninstall is unnecessary
  when the entire temporary device is eligible for deletion.
- **Unmanaged simulator/emulator devices:** shut down and delete a temporary device only
  when it was created solely for this task and all its data is disposable. Keep
  device definitions and data otherwise; shut down a kept device only when this
  task booted it. The shared retention and consumer check above applies to both
  shutdown and deletion. Use platform tooling scoped to the exact Simulator ID
  or Android AVD; a running Android serial alone does not identify the saved AVD
  to delete. Preserve physical devices, shared runtimes, and SDKs.
- **Xcode DerivedData (macOS/Xcode):** any `xcodebuild` run without `-derivedDataPath`, even
  `-showBuildSettings`, can leave a folder in `~/Library/Developer/Xcode/DerivedData` (or the
  configured DerivedData location), often without an `info.plist`. Find each folder's owner before
  removing a worktree, because coroner matches folder names to project files still on disk. If
  `coroner` is installed, scan the DerivedData location together with the worktree and read
  `owner.path`. Otherwise read `WorkspacePath` from the folder's `info.plist`.
  - **Removing a worktree:** also remove the folders whose owner is inside it.
  - **Housekeeping, owner missing:** remove a folder whose owner path no longer exists on disk. It is a
    regenerable cache regardless of who removed the worktree.
  - **Housekeeping, owner `unknown`:** scan the DerivedData location in one coroner run with every
    folder that holds checkouts on this machine, so an unmatched name means no checkout there made it.
    Remove only `SourcePackages`, `Build`, `Index.noindex` and `ModuleCache.noindex` inside the
    folder, and only when its `lends_to` and `in_use_by` are both empty lists and nothing in it
    changed in the last 24 hours. Keep `Logs`, which can hold test results.
  - Leave every other folder untouched, including one whose owner you could not check.
