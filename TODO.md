# TODO

## Open

- [ ] **Remove the marine ecoregions, or find another data source.** The terms
      in the WWF/TNC archive forbid redistribution without the authors'
      approval, so the installers leave the layer out and only
      `scripts/fetch_data.py` fetches it. A new source must allow
      redistribution. Either way, change `scripts/fetch_data.py`,
      `NOT_REDISTRIBUTED` in `packaging/pymappr.spec` and its test in
      `tests/test_layers.py`, and the data credits in `README.md`. To remove
      the layer, also take `marine_ecoregions` out of `pymappr/geo/layers.py`,
      `pymappr/renderer/tables.py`, `pymappr/ui/control_panel/tables.py` and
      `pymappr/export/layers_config.py`; projects and presets saved with it
      must still open.
- [ ] **Let the options menu sit at the bottom, below the map**, as in the
      classic SimpleMappr. View > Inspector Side has only Left and Right now:
      `pymappr/ui/menus.py`, `_pack_inspector` in `pymappr/app.py`,
      `set_inspector_side` in `pymappr/ui/toolbar.py`, and `inspector_side` in
      `pymappr/files/projects.py`, which reads any value but "left" as "right".

## Done after 1.36.0

Bugs found while porting PyMappr to FerroAtlas, checked on 2026-12-27 against
version 1.36.0 (`1585a25`). All were reproduced except where it says otherwise.
FerroAtlas has the same behavior only where that is said.

### Wrong or missing results

- [x] **Exported scripts drop every point when the data has a text column called
      `Latitude` or `Longitude`** besides the numeric ones (`lat_dd`, `lon_dd`).
      The script reports "skipped 1 row(s) without numeric coordinates". The
      coordinates are written under the same two names:
      `pymappr/export/config.py:175` and `:235`. Use a name no column has.
- [x] **The globe loses a wedge of borders when its edge touches a pole.** With
      `map.projection=Globe`, `map.proj_lat0=2` and `map.proj_lon0=0`, a strip
      over West Africa and Europe has no borders. Look at `_cap_clip` in
      `pymappr/geo/projections.py:438`, where the cap encloses a pole.
- [x] **Winkel Tripel uses standard parallel 0** instead of 50.46°. Add
      `+lat_1=50.4597762522` in `pymappr/geo/projections.py:22`. Longitude 90 at
      latitude 45 then falls at 7,045 km instead of 8,866. FerroAtlas matches
      the present map, so change both or neither.
- [x] **The script of an 8 cm wide world map draws a shorter figure than the
      saved image:** 630 × 318 pixels against 629 × 458. The height is worked
      out from the view at `pymappr/export/config.py:299`. FerroAtlas does the
      same.
- [x] **An inset over the date line is cut off at 180°.** Use Current View near
      Fiji gives 170 to 190, and `inset_options` in
      `pymappr/ui/control_panel/map_tab.py:218` holds it to 180. Seen in the code
      only, not tried in the window.

### Errors

- [x] **The same column for Color by and Symbol by, with counts on, stops the
      map:** `ValueError: Grouper for 'name1' not 1-dimensional`. `legend.py`
      asks for the column twice: `pairs` at `pymappr/styling/legend.py:256`.
- [x] **The biodiversity layer cannot be drawn:** `GEOSException: Points of
      LinearRing do not form a closed linestring`. The downloaded shapefile has
      a ring that is not closed. Close it when it is read,
      `pymappr/geo/layers.py:347`, and in the exported scripts.
- [x] **The marine ecoregions cannot be downloaded:** the address in
      `scripts/fetch_data.py:107` answers HTTP 500. It needs another source,
      here and in FerroAtlas.
- [x] **`--set map.graticule=none` is refused**, though `_pick` in
      `pymappr/headless/settings.py:228` looks at "none" as if to take it for
      Off. The same goes for every choice that has Off.

### Reading files

- [x] **A `.txt` file with one column is split on a letter:** `Name` becomes the
      columns `Na` and `e`. pandas guesses the separator at
      `pymappr/files/data_loader.py:111`. Accept only a comma, semicolon, tab,
      bar or space.
- [x] **Row numbers in messages are wrong after a quoted field with a line break
      that has a space before its opening quote** (`z, "a` …). `_text_row_lines`
      (`pymappr/files/data_loader.py:180`) does not skip that space as
      `read_csv` does; `skipinitialspace=True` for `csv.reader` should do it.
- [x] **`combine_name_columns` drops `source_rows`**, so the rows of the file are
      no longer known after columns are combined. Pass them on at
      `pymappr/files/data_loader.py:466`.
- [x] **One extra separator at the end of a later row stops the whole file:**
      `Expected 3 fields in line 3, saw 4`. FerroAtlas refuses it as well.

### New feature

- [x] **Click a plotted point to see the record it came from.** On a flat
      projection, with no toolbar tool active: the dataset, the row in the
      file, the name columns and the coordinates.
