# PyMappr

PyMappr is a remake of [SimpleMappr](https://www.simplemappr.net/) as an
offline desktop application, written in Python. Load a table of localities,
style the points, and export a map ready for a paper.

![PyMappr](https://img.shields.io/badge/platform-Windows%20%7C%20Linux%20%7C%20macOS-blue)
[![DOI](https://zenodo.org/badge/DOI/10.5281/zenodo.21522496.svg)](https://doi.org/10.5281/zenodo.21522496)

![PyMappr main window with hornbill localities across South and Southeast Asia, grouped by genus](docs/images/app_points.png)

## Download

Get the latest build for your platform from the
[releases page](../../releases). Releases are shipped on a rolling basis and a new release is built each time a pull
request is merged into `main`.

| Platform       | File                                     | Install |
|----------------|------------------------------------------|---------|
| Windows        | `PyMappr-Setup-<version>.exe`             | Run the installer |
| macOS          | `PyMappr-<version>-macOS.dmg`             | Open and drag to Applications |
| Linux (Ubuntu) | `pymappr_<version>_amd64.deb`             | `sudo apt install ./pymappr_<version>_amd64.deb` |
| Linux (Fedora) | `pymappr-<version>-1.<dist>.x86_64.rpm`   | `sudo dnf install ./pymappr-<version>-*.x86_64.rpm` |
| Linux (Arch)   | `pymappr-<version>-1-x86_64.pkg.tar.zst`  | `sudo pacman -U pymappr-<version>-1-x86_64.pkg.tar.zst` |
| Any Linux      | `PyMappr-<version>-linux-<distro>-x86_64.tar.gz` | Extract and run `PyMappr/PyMappr` |

The [Releases tab](../../releases) is the only official download source.

### Checking a download

Each release has a `SHA256SUMS` file with the checksum of every installer and
archive. In the folder you downloaded to:

```bash
sha256sum --check --ignore-missing SHA256SUMS      # Linux
shasum -a 256 --check --ignore-missing SHA256SUMS  # macOS
```

On Windows, compare `Get-FileHash PyMappr-Setup-<version>.exe` in PowerShell
with the file's line in `SHA256SUMS`.

The Linux packages and `SHA256SUMS` are also signed with
[Sigstore](https://www.sigstore.dev), which proves that this repository's
release workflow built them. Extract `PyMappr-<version>-signatures.zip` beside
the download, then check with
[cosign](https://docs.sigstore.dev/cosign/system_config/installation/):

```bash
file=pymappr_<version>_amd64.deb
cosign verify-blob --bundle "$file.sigstore.json" \
  --certificate-identity-regexp '^https://github\.com/CalebHendren/PyMappr/\.github/workflows/build-release\.yml@' \
  --certificate-oidc-issuer https://token.actions.githubusercontent.com \
  "$file"
```

## Quick start from source

Requires Python 3.11+ with Tk support.

```bash
pip install -r requirements.txt
python scripts/fetch_data.py   # one-time data download (~165 MB core;
                                # add --skip-extras to skip biodiversity/ecoregion overlays)
python -m pymappr
```

## What it does

### Getting points in

- Load points from CSV, TSV or Excel. Every import starts with a
  column-mapping step, so the columns can be in any order.
- Type points in by hand, in decimal degrees or DMS, or click to place them
  on the map.
- Click a point on a flat map to see the record it came from: its row in the
  file, its names and its coordinates.

![Column mapping dialog shown on import](docs/images/column_mapper.png)

### Styling and legend

- Group, color or shape points by any name column. Two attributes at once
  (e.g. color by Family, symbol by Genus) give a compact legend.
- Open symbols for chosen rows: with Type status = Holotype, type
  localities draw as the outline of their species' symbol, and a legend row
  says what the open symbols mark.
- Palettes: the default, a colourblind-safe one (Okabe-Ito), and black &
  white with a settable point outline for outlined markers.
- Legend position, columns, marker scale and spacing, with bold, italic or
  underline for the labels and title. **Customize Legend…** renames, hides,
  reorders and restyles individual rows.
- Presets save every setting except your data and zoom, to apply to any
  other project in one click. The built-in Standard preset sets up a
  journal figure (see [below](#publication-ready-figures)).

### The map

- About 30 Natural Earth layers you can switch on and off (borders, cities,
  water, physical features, infrastructure). Detail switches between 110m,
  50m and 10m as you zoom.
- Six map projections, a Globe (orthographic) view you can drag to spin, and
  regional Lambert projections, all reprojected live.
- Continent presets, a graticule, a compass, and a legend and labels you can
  drag into place.
- A geodesically measured scale bar in kilometres, miles or both, with
  corner, segmented or plain styling, an automatic or fixed length, and
  drag-to-place. The north arrow takes the same placement controls.
- An inset map in any corner. As a locator it shows the state, country,
  continent or world around the map, with a box marking the area the map
  covers. As a close-up it shows an area too small to see on the map
  (Hawaii on a world map, say), and the box goes on the map instead. Pick
  the inset's projection (a globe turned to face the map is one choice),
  its layers and whether it shows your points. **Use Current View** sets a
  close-up's area: zoom in on it, click, and zoom back out.
- Landscape or portrait framing. The New Zealand, Madagascar and Florida
  maps in the [gallery](#gallery) are portrait.

More examples, including bathymetry, boundaries, time zones, and basemap
renders, are in [`docs/images/`](docs/images).

### Output

- Save the map as PNG, JPEG, TIFF, PDF, SVG or WebP at the DPI you choose,
  as on screen or at a print width (17 cm for a Zootaxa / Phytotaxa page,
  8 cm for one column, or any width in cm), so text prints at its point
  size. TIFFs are LZW-compressed and greyscale when the map has no colour;
  PDF and SVG text stays editable.
- Export it as a self-contained Python (matplotlib) or R (ggplot2) script
  that redraws it, inset map included, outside PyMappr. Run the script with
  `--install-deps` to have it install what it needs.
- Projects (`.pymappr` files) save your datasets and settings, with
  autosave/restore, and export/import for sharing.

### Command line

The same maps, without the window. `render` makes one, `batch` makes many:

```bash
pymappr render points.csv --combine Genus,Species --preset Standard -o fig1.tif
pymappr render fig1.pymappr --data new.csv -o fig2.tif     # the same map, new data
pymappr batch points.csv --by Species --preset Standard --same-area --out-dir maps
pymappr render points.csv --set map.projection=Robinson --set map.ocean=blue -o map.pdf
```

A project saved in the app works as a template: set a map up once in the
window, then give it other data. It is drawn at the size it had in the window
unless `--size` says otherwise. `pymappr options` lists every setting `--set`
takes, `pymappr inspect` shows what a file holds, and `pymappr render --help`
the rest.

| Installed from | Type |
|----------------|------|
| Linux package  | `pymappr` |
| Linux archive  | `PyMappr/PyMappr` |
| macOS          | `/Applications/PyMappr.app/Contents/MacOS/PyMappr` |
| Windows        | `pymappr-cli.exe`, in the folder PyMappr was installed to |
| Source         | `python -m pymappr` |

### MCP server

`pymappr mcp` lets an AI agent make maps through the
[Model Context Protocol](https://modelcontextprotocol.io): it can read a data
file, plot and style it, look at the map, and save it. Most clients take an
entry such as this one (the command is the one from the table above):

```json
{
  "mcpServers": {
    "pymappr": { "command": "pymappr", "args": ["mcp"] }
  }
}
```

It runs on your computer and uses no network. It reads the files the agent
names and writes only where the agent is told to save, and it replaces a file
only when asked to.

### Light and dark

PyMappr follows your system's appearance. **View > Appearance** holds it to
light or dark instead. The map itself looks the same in both, and so does
every file you save.

The settings panel sits at the right of the map. **View > Inspector Side**
moves it to the left, or to the bottom, below the map, as in SimpleMappr.

![The main window in the dark appearance](docs/images/app_dark.png)

## Publication-ready figures

1. **Data tab > Combine Columns…** joins Genus and Species into one name
   column and groups by it, so each legend line reads *Eleusis chapadensis*.
   The source file is left as it is.
2. **Data tab > Presets**, choose **Standard** and
   click **Apply**. It sets the map up for Zootaxa,
   Phytotaxa and similar journals: black & white points with black outlines
   and varied shapes, a plain boxed legend with italic names sorted A-Z,
   shaded by genus and without a heading (unless you typed one), holotypes
   as open symbols when a Type status column names them, and export at
   600 DPI and 17 cm wide. Datasets with no Color by are colored by the
   parent name column, and a legend order you set by hand is kept. Rows you
   restyled with Customize Legend keep their styling. Adjust anything
   else, then **Save Current As…** to keep it as your own preset.
3. **File > Save Map As…** and pick TIFF or PDF. A 600-DPI black & white
   TIFF comes out greyscale and LZW-compressed, well under the 2 MB at which
   Zootaxa asks for JPEG instead.

![The app after Combine Columns and the Standard preset](docs/images/app_publication.png)

![Beetle localities with the Standard preset: black and white markers and one italic "Genus species" per legend line](docs/images/publication_style.png)

### Gallery

The settings in each map below suit its data, and every map has a
labelled grid. The localities are generated for illustration, not real
records. They are in [`sample_data/gallery/`](sample_data/gallery) if you
want to try them.

| Worldwide | Worldwide |
|---|---|
| ![Danaus plexippus, D. chrysippus and D. genutia on a Robinson world map over grey relief](docs/images/gallery_monarchs.png) | ![Chelonia mydas, Caretta caretta and Dermochelys coriacea on a Mollweide map with bathymetry](docs/images/gallery_sea_turtles.png) |
| Robinson over grey shaded relief, colourblind-safe colours, and a one-row legend. | Mollweide with bathymetry for marine species, black & white symbols, and point counts in the legend. |
| **Continent: Africa** | **Continent: Australia** |
| ![Pan troglodytes, Pan paniscus and Gorilla gorilla on a Lambert map of Africa with rivers and lakes](docs/images/gallery_great_apes.png) | ![Macropus giganteus, M. fuliginosus and Osphranter rufus across Australia with deserts and state borders](docs/images/gallery_kangaroos.png) |
| Lambert projection with rivers and lakes (the Congo divides chimpanzees from bonobos), and a nested genus / species key. | The Standard preset, with deserts and playas for the arid interior, state borders, a scale bar and a north arrow. |
| **Country: New Zealand** | **Country: Madagascar** |
| ![Apteryx mantelli, A. haastii and A. owenii in New Zealand over colour shaded relief](docs/images/gallery_kiwi.png) | ![Lemur catta, Eulemur fulvus and Propithecus verreauxi in Madagascar over ecoregions, holotypes as open symbols](docs/images/gallery_lemurs.png) |
| Colour shaded relief showing the Southern Alps, outlined colour points, and a larger legend key. | Terrestrial ecoregions, black & white symbols, holotypes as open symbols, and a globe inset placing the island. |
| **US state: Florida** | **US state: California** |
| ![Alligator mississippiensis, Crocodylus acutus and Gopherus polyphemus in Florida with counties, rivers and lakes](docs/images/gallery_florida_herps.png) | ![Quercus lobata, Q. douglasii and Q. agrifolia in California over shaded relief](docs/images/gallery_california_oaks.png) |
| County lines for county records, rivers and lakes, and a titled legend. | Shaded relief separating the valley, foothill and coast species, and a frameless legend. |
| **US counties: Lancaster and Saunders, Nebraska** | **US counties: Great Smoky Mountains** |
| ![Cicindela nevadica lincolniana, C. circumpicta and C. togata around Lincoln, Nebraska, with an inset map of Nebraska](docs/images/gallery_tiger_beetles.png) | ![Plethodon jordani, P. glutinosus and Desmognathus imitator in Tennessee and North Carolina counties, with an inset map of the United States](docs/images/gallery_salamanders.png) |
| Labelled counties, and an inset of the state with its counties, the two on the map boxed. | The Standard preset across four counties on the state line, with the contiguous United States as the inset. |
| **Worldwide, with a close-up inset** | **Country with outlying islands: Ecuador** |
| ![Harmonia axyridis, Coccinella septempunctata and Hippodamia variegata worldwide, with an inset of the Hawaiian Islands](docs/images/gallery_lady_beetles.png) | ![Dynastes hercules and Megasoma actaeon in mainland Ecuador, with Stomion helopoides and S. laevigatum in an inset of the Galapagos](docs/images/gallery_ecuador_beetles.png) |
| The Hawaiian records are a speck at world scale, so an inset blows them up and a box on the map shows where they are. | The Galapagos lie off the map of the mainland, so they get an inset of their own, and their records show there. |

## Why PyMappr over AI

You can ask a chatbot to draw a distribution map, and it may draw a good one.
Ask again with the same data and the same prompt, though, and you will
usually get a different map. Large language models are non-deterministic:
their output varies from run to run, and the model behind a chat service can
change without notice. A figure made that way cannot be reproduced exactly,
which matters when it has to hold up through revisions and replication.

PyMappr draws the same map from the same data and settings every time. There
is no sampling step, so the inputs fully describe the figure:

- Save the map as a project (`.pymappr`) and reopen it later to get the same
  map, or send it to a co-author.
- Export a Python or R script that redraws the map without PyMappr, and
  archive it with your data or include it as supplementary material.
- Every release stays on the [releases page](../../releases). If a reviewer
  asks for a change a year from now, install the version you used (shown
  under **Help > About PyMappr**) and you are back where you were. Give that
  version number in your methods section.

## CSV format

Any number of name columns followed by Longitude/Latitude, in any order. You
confirm the mapping on import.

| Genus       | Species       | Longitude   | Latitude    |
|-------------|---------------|-------------|-------------|
| Eleusis     | chapadensis   | -68.4349    | -12.3541    |
| Xanthopygus | orinocensis   | 67°33'37"W  | 10°18'29"N  |

With Genus and Species in separate columns like this, **Combine Columns…**
on the Data tab puts both on one legend line without editing the file:

![Combine Columns dialog joining Genus and Species](docs/images/combine_columns.png)

[`sample_data/`](sample_data) has sample datasets for beetles, hornbills,
seabirds, and orchids.

## MiniMappr (browser version)

**MiniMappr** is a browser-only edition of PyMappr at
[calebhendren.github.io/PyMappr](https://calebhendren.github.io/PyMappr/). It
covers the core workflow with nothing to install. Its source is on the
[`minimappr`](https://github.com/CalebHendren/PyMappr/tree/minimappr) branch
of this repository, which GitHub Pages serves.

## Development

```bash
python -m pytest tests/            # the test suite (a few tests need the map data)
python scripts/make_screenshots.py # regenerate the README map images
python scripts/make_screenshots.py --out preview --all  # render check, more layers
python scripts/make_app_screenshot.py  # the app screenshots (needs a display)
```

Project layout:

- `pymappr/files/coords.py` - decimal/DMS coordinate parsing
- `pymappr/files/data_loader.py` - CSV/TSV/Excel reading and column mapping
- `pymappr/files/projects.py` - project files, settings, session autosave
- `pymappr/geo/layers.py` - Natural Earth layer store and on-disk frame cache
- `pymappr/geo/projections.py` - map projections (pyproj)
- `pymappr/renderer/` - matplotlib map rendering, one module per concern
  (view, layers, overlays, labels, points and legend, mouse, blit), plus the
  layer style tables shared with code export
- `pymappr/styling/styles.py` - point styles and group/color-by styling
- `pymappr/styling/legend.py` - legend options and legend rows
- `pymappr/styling/decorations.py` - scale bar and compass options
- `pymappr/styling/layout.py` - what every dataset draws (shared by the app
  and code export)
- `pymappr/export/` - Python/R code export: `codegen.py` is the entry point,
  `config.py` and `layers_config.py` collect the map settings,
  `python_script.py` and `r_script.py` write the scripts, and `templates/`
  holds the drawing code every exported script ends with
- `pymappr/geo/downloads.py` - where the optional layers come from, and their
  download (shared by the app and `scripts/fetch_data.py`)
- `pymappr/updates.py` - daily update check against the GitHub releases API
- `pymappr/whats_new.py` - the notes shown once after an update; add those of
  each release here
- `pymappr/app.py` - the main window, put together from the handler mixins in
  `pymappr/handlers/` (project files, state, datasets, presets, map settings)
- `pymappr/headless/` - maps without the window: `document.py` is a map to
  build up and save, `settings.py` its settings by name, `cli.py` the command
  line and `mcp_server.py` the MCP server
- `pymappr/ui/` - the Tkinter interface: the toolbar, the menus, the dialogs
  (all built on `dialog.py`) and the shared controls (`controls.py`)
- `pymappr/ui/control_panel/` - the inspector beside or below the map (one module per
  tab, plus its tables and widget builders)
- `pymappr/ui/theme/` - the light and dark appearances: macOS's own widgets
  on a Mac, and a ttk theme drawn to match them on Windows and Linux
- `scripts/fetch_data.py` - downloads and prepares the bundled map data
- `packaging/` - PyInstaller spec, Inno Setup script, Linux/Fedora/Arch packaging

Building the release packages is automated by
[`build-release.yml`](.github/workflows/build-release.yml); see
`packaging/` for local build scripts per platform.

## Support Me

If PyMappr is useful to you, you can support its development on Ko-fi:
[**ko-fi.com/calebhendren**](https://ko-fi.com/calebhendren)

## Citation

Citing PyMappr is not necessary, but it is welcome:

> Hendren, Caleb. *PyMappr* [computer software].
> https://github.com/CalebHendren/PyMappr
> https://doi.org/10.5281/zenodo.21522496

## Data credits

Map data from [Natural Earth](https://www.naturalearthdata.com/) (public
domain). The optional Biodiversity & ecoregions overlays (Terrestrial
ecoregions from [RESOLVE Ecoregions 2017](https://ecoregions.appspot.com/) and
Biodiversity hotspots from [Conservation International, 2016.1](https://zenodo.org/records/3261807),
and Marine provinces from
[Duke University, EMODnet Ingestion](https://zenodo.org/records/24752821),
after Longhurst 2006, *Ecological Geography of the Sea*, and Flanders Marine
Institute 2009, *Longhurst Provinces*) come with the installers. The ecoregions
and the marine provinces are CC-BY 4.0, the hotspots CC-BY-SA 4.0. When you run
PyMappr from source, `scripts/fetch_data.py` downloads them, and if one is
missing, ticking its box in the app offers to download it.

