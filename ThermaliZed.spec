# -*- mode: python ; coding: utf-8 -*-
import importlib.util
import pkgutil
import sys
from pathlib import Path
from PyInstaller.utils.hooks import collect_submodules

# Plain `pyinstaller` leaves the project out of sys.path: collect_submodules() would
# then find nothing, and the app would start without any plugin.
sys.path.insert(0, SPECPATH)

APP_VERSION = Path('VERSION').read_text(encoding='utf-8').strip()

hiddenimports = [
    'cv2',
    'numpy',
    'PIL',
    'PIL.ImageTk',
    'PIL._tkinter_finder',
    'tkinter',
    'openpyxl',
]
hiddenimports += collect_submodules('src.core.components')
hiddenimports += collect_submodules('src.utils')
hiddenimports += collect_submodules('src.gui')


def stdlib_modules():
    """The standard library: plugins added by the user may import any of it."""
    skipped = {'antigravity', 'ensurepip', 'idlelib', 'lib2to3', 'pydoc_data', 'test', 'this',
               'turtledemo', 'venv'}
    for name in sorted(sys.stdlib_module_names - skipped):
        spec = None if name.startswith('_') else importlib.util.find_spec(name)
        if spec is None:  # private, or for another system
            continue
        yield name
        for path in spec.submodule_search_locations or ():
            for module in pkgutil.iter_modules([path], name + '.'):
                if not module.name.rpartition('.')[2].startswith(('_', 'test')):
                    yield module.name


hiddenimports += stdlib_modules()

if sys.platform == 'darwin':
    hiddenimports += [
        'src.core.device.base',
        'src.core.device.platforms.macos',
        'src.core.device.platforms.macos_delegate',
    ]
else:
    hiddenimports += [
        'src.core.device.base',
        'src.core.device.platforms.opencv_backend',
    ]


def tree_datas(root):
    """(source, destination dir) pairs for every file under root, minus junk."""
    return [
        (str(path), str(path.parent))
        for path in sorted(Path(root).rglob('*'))
        if path.is_file()
        and '__pycache__' not in path.parts
        and path.suffix != '.pyc'
        and path.name != '.DS_Store'
    ]


a = Analysis(
    ['main.py'],
    pathex=[],
    binaries=[],
    datas=[
        ('VERSION', '.'),
        ('thermalized.png', '.'),
        ('LICENSE', '.'),
        *tree_datas('plugins'),
        *tree_datas('src/core/components'),
    ],
    hiddenimports=hiddenimports,
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=[],
    noarchive=False,
    optimize=0,
)
# OpenCV only needs this 28 MB library for video files. Cameras use DirectShow.
a.binaries = [b for b in a.binaries if 'opencv_videoio_ffmpeg' not in b[0]]
pyz = PYZ(a.pure)

exe = EXE(
    pyz,
    a.scripts,
    [],
    exclude_binaries=True,
    name='ThermaliZed',
    icon='thermalized.png' if sys.platform == 'win32' else None,
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=False,
    console=False,
    disable_windowed_traceback=False,
    argv_emulation=False,
    target_arch=None,
    codesign_identity=None,
    entitlements_file=None,
)
coll = COLLECT(
    exe,
    a.binaries,
    a.datas,
    strip=False,
    upx=False,
    upx_exclude=[],
    name='ThermaliZed',
)

if sys.platform == 'darwin':
    app = BUNDLE(
        coll,
        name='ThermaliZed.app',
        icon='./thermalized.icns',
        bundle_identifier='com.simonpra.thermalized',
        info_plist={
            'CFBundleShortVersionString': APP_VERSION,
            'CFBundleVersion': APP_VERSION,
            'NSCameraUsageDescription': (
                'ThermaliZed requires camera access to view and process '
                'thermal USB video streams.'
            ),
        },
    )
