# Local build signing key

`totk-local.p12` is the certificate every local build of this fork is signed with, so a new APK installs **over**
the previous one (`adb install -r`) and keeps its data: the imported game, the shader seed and the saves in the
app's private storage. Android only accepts an update from the same certificate, so every later build must be
signed with this file. This repository is private and the password is written here on purpose (the owner's
choice): anyone who can read the repository can sign an update that Android accepts as this app, so treat
repository access as app-signing access.

| | |
| --- | --- |
| File | `games/totk/android/keys/totk-local.p12` (PKCS#12, key + certificate) |
| Alias | `totk-local` |
| Password | `TotK-Local-2026` |
| Certificate | `CN=TotK Native local build`, self-signed, RSA-4096, valid until 2056-11-23 |
| SHA-256 | `030c0868ecef81cf4f4f10d9dfc265c9e8a2131713369f08573a2b79558585ed` |
| Builds | `1.0.2-local` / versionCode `10004` and later |

This is a **local** key, not the project's release key (the public release key is described in
[`docs/building.md`](../../../../docs/building.md#the-release-apk)). If this file is ever lost, the installed app
cannot be updated in place any more: export the saves (Saves → Export), uninstall, install the new build and run
setup again.

## Building with it

```sh
export TOTK_KEY_PASS='TotK-Local-2026'
python3 games/totk/android/build_release.py \
  --ndk <Android NDK r28> \
  --turnip <pinned Turnip driver.so> \
  --key games/totk/android/keys/totk-local.p12 --key-pass-env TOTK_KEY_PASS \
  --version-code 10005 --version-name 1.0.3-local \
  -o TotK-Native-1.0.3-local.apk
```

`--version-code` must be **higher** than the build on the device: Android refuses a downgrade. The tablet ran
`10004` (`1.0.2-local`) when this key was added, so the next build uses `10004` or higher - the version name is
free-form (`-local` also keeps the in-app update check quiet).

## Updating the tablet

```sh
adb install -r TotK-Native-1.0.3-local.apk
```

Same certificate: the app's data (imported game, shaders, saves) is kept and the game starts without a new setup.
A build signed with another key is refused with `INSTALL_FAILED_UPDATE_INCOMPATIBLE`, and uninstalling first
deletes the app's private storage - the imported game and the saves included.
