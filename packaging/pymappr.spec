# PyInstaller spec for PyMappr (Windows, macOS, and Linux).
#
#   pyinstaller packaging/pymappr.spec
#
# Expects data/ to be populated first (python scripts/fetch_data.py).
# Produces dist/PyMappr as a onedir bundle - fast startup and friendly to
# the platform packaging scripts in this directory. On macOS it also
# produces dist/PyMappr.app.

import sys
from pathlib import Path

from PyInstaller.utils.hooks import collect_data_files, collect_submodules

SPEC_DIR = Path(SPECPATH).resolve()
REPO_ROOT = SPEC_DIR.parent
DATA_DIR = REPO_ROOT / "data"
ICON = DATA_DIR / "icon" / "pymappr.ico"

_init = (REPO_ROOT / "pymappr" / "__init__.py").read_text(encoding="utf-8")
VERSION = next(line.split('"')[1] for line in _init.splitlines()
               if line.startswith("__version__"))

# Layers whose terms do not let a package carry them. fetch_data.py stopped
# downloading this one after 1.36.0, but a data folder may still have it.
NOT_REDISTRIBUTED = {"marine_ecoregions"}

# The layers fetch_data.py may skip when a source is down. People who install
# PyMappr should not have to fetch them, so no package is built without them.
sys.path.insert(0, str(REPO_ROOT))
from pymappr.geo.downloads import EXTRA_LAYERS

_missing = [layer.directory for layer in EXTRA_LAYERS
            if not (DATA_DIR / "shapes" / layer.directory
                    / f"{layer.directory}.shp").exists()]
if _missing:
    raise SystemExit(f"map data missing: {', '.join(_missing)}; "
                     "run scripts/fetch_data.py again")

datas = [
    *((str(folder), f"data/shapes/{folder.name}")
      for folder in sorted((DATA_DIR / "shapes").iterdir())
      if folder.is_dir() and folder.name not in NOT_REDISTRIBUTED),
    (str(DATA_DIR / "basemap"), "data/basemap"),
    (str(DATA_DIR / "icon"), "data/icon"),
    # The code export reads its script templates as text rather than
    # importing them, so they have to be collected by hand.
    (str(REPO_ROOT / "pymappr" / "export" / "templates"),
     "pymappr/export/templates"),
]
binaries = []

# pyinstaller-hooks-contrib has no hook for pyogrio, so collect it by hand:
# geopandas imports it lazily and its GDAL/PROJ resource directories
# (pyogrio/gdal_data, pyogrio/proj_data) are plain data files.
datas += collect_data_files("pyogrio")

# The Windows wheels are delvewheel-repaired: GDAL and its dependent DLLs
# live in a "pyogrio.libs" directory next to the package, which PyInstaller
# does not pick up on its own. Without it the frozen app dies on startup
# with "GDAL DLL could not be found. It must be on the system PATH."
try:
    from PyInstaller.utils.hooks import collect_delvewheel_libs_directory

    datas, binaries = collect_delvewheel_libs_directory(
        "pyogrio", datas=datas, binaries=binaries
    )
except ImportError:
    # Older PyInstaller: bundle the .libs directory manually. pyogrio's
    # delvewheel patch calls os.add_dll_directory on it at import time.
    import pyogrio

    _libs = Path(pyogrio.__file__).resolve().parent.parent / "pyogrio.libs"
    if _libs.is_dir():
        binaries += [
            (str(f), "pyogrio.libs") for f in _libs.iterdir() if f.is_file()
        ]

a = Analysis(
    [str(REPO_ROOT / "pymappr" / "__main__.py")],
    pathex=[str(REPO_ROOT)],
    datas=datas,
    binaries=binaries,
    hiddenimports=[
        "pymappr.app",
        "pymappr.headless.cli",
        "pymappr.headless.mcp_server",
        "matplotlib.backends.backend_tkagg",
        # matplotlib loads these only when a PDF or SVG is saved; without
        # them the frozen app cannot save either.
        "matplotlib.backends.backend_pdf",
        "matplotlib.backends.backend_svg",
        # pandas loads its Excel engine lazily; without this the frozen
        # app cannot import .xlsx, .xls or .ods workbooks.
        "openpyxl",
        "xlrd",
        *collect_submodules("odf"),
        # Pillow finds Tk through this module at runtime, when matplotlib's
        # toolbar makes its icons; without it the frozen app dies on start
        # with "No module named 'PIL._tkinter_finder'".
        "PIL._tkinter_finder",
        *collect_submodules("pyogrio", filter=lambda name: ".tests" not in name),
    ],
    excludes=[
        # Heavy optional deps pulled in by pandas/matplotlib that PyMappr
        # never uses - keeps the bundle smaller.
        "IPython", "jedi", "notebook", "pytest", "sphinx",
        "matplotlib.backends.backend_qt5agg", "PyQt5", "PyQt6", "PySide2",
        "PySide6",
    ],
    noarchive=False,
)

pyz = PYZ(a.pure)

exe = EXE(
    pyz,
    a.scripts,
    exclude_binaries=True,
    name="PyMappr",
    icon=str(ICON) if sys.platform == "win32" else None,
    console=False,
    upx=False,
)

# A Windows program is either for a console or not. The app is not, so the
# command line and the MCP server get a program of their own beside it.
programs = [exe]
if sys.platform == "win32":
    programs.append(EXE(
        pyz,
        a.scripts,
        exclude_binaries=True,
        name="pymappr-cli",
        icon=str(ICON),
        console=True,
        upx=False,
    ))

coll = COLLECT(
    *programs,
    a.binaries,
    a.datas,
    name="PyMappr",
    upx=False,
)

if sys.platform == "darwin":
    app = BUNDLE(
        coll,
        name="PyMappr.app",
        # PyInstaller turns the .ico into an .icns with Pillow.
        icon=str(ICON),
        bundle_identifier="com.calebhendren.pymappr",
        version=VERSION,
        info_plist={
            # Without this macOS may hold the app to the light appearance.
            "NSRequiresAquaSystemAppearance": False,
            "NSHighResolutionCapable": True,
        },
    )
