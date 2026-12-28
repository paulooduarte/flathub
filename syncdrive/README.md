# SyncDrive

Keep folders in sync between Google Drive and OneDrive.

![Screenshot](data/screenshots/main.png)

SyncDrive is a small GTK 4 / libadwaita front end for [rclone](https://rclone.org).
Files go straight from one cloud to the other; nothing is stored on your computer.

- Connect both accounts through the web browser (OAuth; SyncDrive never sees your password)
- Create jobs in three modes:
  - **Copy**: copies new and changed files, never deletes
  - **Mirror**: makes the destination identical to the source (`rclone sync`)
  - **Two-way**: applies changes in both directions (`rclone bisync`)
- **Simulate** any job first (`--dry-run`)
- Progress, speed, remaining time and a detailed log
- Optional automatic sync at a fixed interval while the app is open

SyncDrive is not affiliated with Google or Microsoft.

## Building

With Flatpak (recommended):

```sh
flatpak install flathub org.gnome.Sdk//50 org.gnome.Platform//50
flatpak-builder --user --install --force-clean build-dir io.github.paulooduarte.SyncDrive.yml
flatpak run io.github.paulooduarte.SyncDrive
```

Without Flatpak you need Python 3, PyGObject, GTK 4, libadwaita ≥ 1.5, meson and `rclone` in `PATH`:

```sh
meson setup build --prefix="$PWD/_install"
meson test -C build
meson install -C build
./_install/bin/syncdrive
```

## Where data is stored

- Jobs and settings: `$XDG_CONFIG_HOME/syncdrive/syncdrive.json`
- rclone accounts (OAuth tokens): `$XDG_CONFIG_HOME/syncdrive/rclone.conf`
- Two-way sync state: `$XDG_CACHE_HOME/syncdrive/bisync`

Inside Flatpak these live under `~/.var/app/io.github.paulooduarte.SyncDrive/`.

## License

GPL-3.0-or-later. rclone is MIT licensed.
