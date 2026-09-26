project(
  'syncdrive',
  version: '1.0.0',
  meson_version: '>= 0.62.0',
  license: 'GPL-3.0-or-later',
)

i18n = import('i18n')
gnome = import('gnome')

app_id = 'io.github.paulooduarte.SyncDrive'
pkgdatadir = get_option('prefix') / get_option('datadir') / meson.project_name()

subdir('data')
subdir('src')
subdir('po')

test(
  'unit tests',
  import('python').find_installation('python3'),
  args: ['-m', 'unittest', 'discover', '-s', meson.project_source_root() / 'tests'],
  env: ['PYTHONPATH=' + meson.project_source_root() / 'src'],
)

gnome.post_install(
  gtk_update_icon_cache: true,
  update_desktop_database: true,
)
