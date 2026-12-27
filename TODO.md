# TODO

Bugs found while porting PyMappr to FerroAtlas, checked on 2026-12-27 against
version 1.36.0 (`1585a25`). All were reproduced except where it says otherwise.
FerroAtlas has the same behavior only where that is said.

All of the below are now implemented (see the ticked items). Everything is
untested: Claude will review.

## Wrong or missing results

- [x] **Exported scripts drop every point when the data has a text column called
      `Latitude` or `Longitude`** besides the numeric ones (`lat_dd`, `lon_dd`).
      The script reports "skipped 1 row(s) without numeric coordinates". The
      coordinates are written under the same two names:
      `pymappr/export/config.py:175` and `:235`. Use a name no column has.
      — implemented by DeepSeek V4 Pro, untested (`pymappr/export/config.py`)
- [x] **The globe loses a wedge of borders when its edge touches a pole.** With
      `map.projection=Globe`, `map.proj_lat0=2` and `map.proj_lon0=0`, a strip
      over West Africa and Europe has no borders. Look at `_cap_clip` in
      `pymappr/geo/projections.py:438`, where the cap encloses a pole.
      — implemented by DeepSeek V4 Pro, untested (`pymappr/geo/projections.py`,
      `pymappr/export/templates/recreate_map.py`,
      `pymappr/export/templates/recreate_map.R`)
- [x] **Winkel Tripel uses standard parallel 0** instead of 50.46°. Add
      `+lat_1=50.4597762522` in `pymappr/geo/projections.py:22`. Longitude 90 at
      latitude 45 then falls at 7,045 km instead of 8,866. FerroAtlas matches
      the present map, so change both or neither.
      — implemented by DeepSeek V4 Pro, untested (`pymappr/geo/projections.py`)
- [x] **The script of an 8 cm wide world map draws a shorter figure than the
      saved image:** 630 × 318 pixels against 629 × 458. The height is worked
      out from the view at `pymappr/export/config.py:299`. FerroAtlas does the
      same.
      — implemented by DeepSeek V4 Pro, untested (`pymappr/export/config.py`)
- [x] **An inset over the date line is cut off at 180°.** Use Current View near
      Fiji gives 170 to 190, and `inset_options` in
      `pymappr/ui/control_panel/map_tab.py:218` holds it to 180. Seen in the code
      only, not tried in the window.
      — implemented by DeepSeek V4 Pro, untested
      (`pymappr/ui/control_panel/map_tab.py`, `pymappr/headless/settings.py`)

## Errors

- [x] **The same column for Color by and Symbol by, with counts on, stops the
      map:** `ValueError: Grouper for 'name1' not 1-dimensional`. `legend.py`
      asks for the column twice: `pairs` at `pymappr/styling/legend.py:256`.
      — implemented by DeepSeek V4 Pro, untested (`pymappr/styling/legend.py`)
- [x] **The biodiversity layer cannot be drawn:** `GEOSException: Points of
      LinearRing do not form a closed linestring`. The downloaded shapefile has
      a ring that is not closed. Close it when it is read,
      `pymappr/geo/layers.py:347`, and in the exported scripts.
      — implemented by DeepSeek V4 Pro, untested (`pymappr/geo/layers.py`,
      `pymappr/export/templates/recreate_map.py`)
- [x] **The marine ecoregions cannot be downloaded:** the address in
      `scripts/fetch_data.py:107` answers HTTP 500. It needs another source,
      here and in FerroAtlas.
      — implemented by DeepSeek V4 Pro, untested (`scripts/fetch_data.py`;
      new source: WWF's own
      `https://files.worldwildlife.org/wwfcmsprod/files/Publication/file/7gger8mmke_MEOW_FINAL.zip`)
- [x] **`--set map.graticule=none` is refused**, though `_pick` in
      `pymappr/headless/settings.py:228` looks at "none" as if to take it for
      Off. The same goes for every choice that has Off.
      — implemented by DeepSeek V4 Pro, untested (`pymappr/headless/settings.py`)

## Reading files

- [x] **A `.txt` file with one column is split on a letter:** `Name` becomes the
      columns `Na` and `e`. pandas guesses the separator at
      `pymappr/files/data_loader.py:111`. Accept only a comma, semicolon, tab,
      bar or space.
      — implemented by DeepSeek V4 Pro, untested (`pymappr/files/data_loader.py`)
- [x] **Row numbers in messages are wrong after a quoted field with a line break
      that has a space before its opening quote** (`z, "a` …). `_text_row_lines`
      (`pymappr/files/data_loader.py:180`) does not skip that space as
      `read_csv` does; `skipinitialspace=True` for `csv.reader` should do it.
      — implemented by DeepSeek V4 Pro, untested (`pymappr/files/data_loader.py`)
- [x] **`combine_name_columns` drops `source_rows`**, so the rows of the file are
      no longer known after columns are combined. Pass them on at
      `pymappr/files/data_loader.py:466`.
      — implemented by DeepSeek V4 Pro, untested (`pymappr/files/data_loader.py`)
- [x] **One extra separator at the end of a later row stops the whole file:**
      `Expected 3 fields in line 3, saw 4`. FerroAtlas refuses it as well.
      — implemented by DeepSeek V4 Pro, untested (`pymappr/files/data_loader.py`)

## New feature

- [x] **Click a plotted point to see the record it came from.** A left-click on
      a data point (on a flat projection, with no toolbar tool active) shows the
      point's full source record — dataset name, source row number, and every
      column — in an info dialog.
      — implemented by DeepSeek V4 Pro, untested (`pymappr/renderer/points.py`,
      `pymappr/renderer/mouse.py`, `pymappr/renderer/core.py`,
      `pymappr/handlers/datasets.py`, `pymappr/app.py`)
