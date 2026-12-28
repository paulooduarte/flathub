python = import('python')
py = python.find_installation('python3')

conf = configuration_data()
conf.set('PYTHON', py.full_path())
conf.set('VERSION', meson.project_version())
conf.set('localedir', get_option('prefix') / get_option('localedir'))
conf.set('pkgdatadir', pkgdatadir)

configure_file(
  input: 'syncdrive.in',
  output: 'syncdrive',
  configuration: conf,
  install: true,
  install_dir: get_option('bindir'),
  install_mode: 'rwxr-xr-x',
)

install_data(
  'syncdrive/__init__.py',
  'syncdrive/main.py',
  'syncdrive/process.py',
  'syncdrive/rclone.py',
  'syncdrive/store.py',
  'syncdrive/window.py',
  install_dir: pkgdatadir / 'syncdrive',
)
