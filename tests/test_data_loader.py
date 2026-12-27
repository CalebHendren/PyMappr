import textwrap
from pathlib import Path

import pytest

from pymappr.files.data_loader import (ColumnMapping, build_dataset,
                                       build_manual_dataset,
                                       combine_name_columns, guess_mapping,
                                       headers_look_like_data, list_sheets,
                                       load_csv, read_table)


def write(tmp_path, text, name="points.csv"):
    path = tmp_path / name
    path.write_text(textwrap.dedent(text), encoding="utf-8")
    return str(path)


def test_documented_layout(tmp_path):
    """Name 1, Name 2, Longitude, Latitude in order, mixed notations."""
    path = write(tmp_path, """\
        County,City,Longitude,Latitude
        Travis,Austin,-97.7431,30.2672
        King,Seattle,"122°19'59""W","47°36'35""N"
        Suffolk,Boston,71 3 37 W,42 21 33 N
    """)
    ds = load_csv(path)
    assert len(ds) == 3
    assert ds.skipped == []
    assert ds.name_labels[:2] == ["County", "City"]
    row = ds.frame.iloc[1]
    assert row["name1"] == "King"
    assert row["lon"] == pytest.approx(-(122 + 19 / 60 + 59 / 3600))
    assert row["lat"] == pytest.approx(47 + 36 / 60 + 35 / 3600)


def test_header_guessing_out_of_order(tmp_path):
    path = write(tmp_path, """\
        lat,lng,place
        30.5,-97.1,Somewhere
    """)
    frame = read_table(path)
    mapping = guess_mapping(frame)
    assert mapping.longitude == "lng"
    assert mapping.latitude == "lat"
    assert mapping.names[0] == "place"
    ds = build_dataset(frame, mapping)
    assert ds.frame.iloc[0]["lon"] == pytest.approx(-97.1)


def test_short_hints_do_not_match_inside_other_words(tmp_path):
    # "x" sits in Taxon and "y" in Locality; they must not win over the
    # real Long./Lat. columns.
    path = write(tmp_path, """\
        Taxon,Locality,Long.,Lat.
        Eleusis,Manaus,-60.0,-3.1
    """)
    mapping = guess_mapping(read_table(path))
    assert (mapping.longitude, mapping.latitude) == ("Long.", "Lat.")
    assert mapping.names == ["Taxon", "Locality"]


def test_darwin_core_coordinate_headers(tmp_path):
    path = write(tmp_path, """\
        scientificName,decimalLatitude,decimalLongitude
        Eleusis andina,-3.1,-60.0
    """)
    mapping = guess_mapping(read_table(path))
    assert mapping.longitude == "decimalLongitude"
    assert mapping.latitude == "decimalLatitude"


def test_positional_fallback_without_hints(tmp_path):
    path = write(tmp_path, """\
        A,B,C,D
        Travis,Austin,-97.7431,30.2672
    """)
    mapping = guess_mapping(read_table(path))
    assert mapping.names == ["A", "B"]
    assert mapping.names[:2] == ["A", "B"]
    assert (mapping.longitude, mapping.latitude) == ("C", "D")


def test_many_name_columns(tmp_path):
    """More than two name columns are all kept, in order."""
    path = write(tmp_path, """\
        Country,State,County,City,Longitude,Latitude
        United States,Wyoming,Laramie,Cheyenne,-104.8202,41.1400
        United States,Wyoming,Natrona,Casper,-106.3131,42.8666
    """)
    ds = load_csv(path)
    assert len(ds) == 2
    assert ds.name_labels == ["Country", "State", "County", "City"]
    assert ds.name_keys == ["name1", "name2", "name3", "name4"]
    row = ds.frame.iloc[0]
    assert row["name1"] == "United States"
    assert row["name2"] == "Wyoming"
    assert row["name3"] == "Laramie"
    assert row["name4"] == "Cheyenne"


def test_generic_name_labels_option(tmp_path):
    """use_headers=False falls back to Name 1, Name 2, Name 3, ..."""
    path = write(tmp_path, """\
        Country,State,County,City,Longitude,Latitude
        United States,Wyoming,Campbell,Gillette,-105.5022,44.2911
    """)
    frame = read_table(path)
    mapping = guess_mapping(frame)
    mapping.use_headers = False
    ds = build_dataset(frame, mapping)
    assert ds.name_labels == ["Name 1", "Name 2", "Name 3", "Name 4"]
    assert ds.name_labels[0] == "Name 1"


def test_bad_rows_skipped_and_reported(tmp_path):
    path = write(tmp_path, """\
        County,City,Longitude,Latitude
        Travis,Austin,-97.7431,30.2672
        Bad,Row,not-a-number,30.0
        Alameda,Oakland,-122.2711,37.8044
        Off,Planet,-97.0,95.0
    """)
    ds = load_csv(path)
    assert len(ds) == 2
    assert len(ds.skipped) == 2
    assert "row 3" in ds.skipped[0]
    assert "row 5" in ds.skipped[1]


def test_row_numbers_with_headers(tmp_path):
    # With headers=True (the default), row numbering includes the header row.
    # A bad row at index 1 (the second data row) reports as "row 3".
    path = write(tmp_path, """\
        Longitude,Latitude
        -97.7,30.3
        bad,bad
    """)
    frame = read_table(path)
    mapping = ColumnMapping(longitude="Longitude", latitude="Latitude",
                           names=[], header_row=True)
    ds = build_dataset(frame, mapping)
    assert len(ds.skipped) == 1
    assert "row 3" in ds.skipped[0]


def test_row_numbers_header_row_with_generic_labels(tmp_path):
    # A header row is still file line 1 when its text is not used as labels.
    path = write(tmp_path, """\
        Longitude,Latitude
        -97.7,30.3
        bad,bad
    """)
    mapping = ColumnMapping(longitude="Longitude", latitude="Latitude",
                           names=[], use_headers=False, header_row=True)
    ds = build_dataset(read_table(path), mapping)
    assert "row 3" in ds.skipped[0]


def test_row_numbers_without_headers(tmp_path):
    # Without a header row (header_row=False), row numbering starts at 1 with no
    # header offset. A bad row at index 0 (the first data row) reports as "row 1".
    path = write(tmp_path, """\
        bad,bad
        -97.7,30.3
    """)
    frame = read_table(path, headers=False)
    mapping = ColumnMapping(longitude="Column 1", latitude="Column 2",
                           names=[], use_headers=False, header_row=False)
    ds = build_dataset(frame, mapping)
    assert len(ds.skipped) == 1
    assert "row 1" in ds.skipped[0]


def test_explicit_mapping_overrides_guess(tmp_path):
    path = write(tmp_path, """\
        ignored,x,y
        junk,-97.1,30.5
    """)
    mapping = ColumnMapping(longitude="x", latitude="y", names=["ignored"])
    ds = build_dataset(read_table(path), mapping)
    assert len(ds) == 1
    assert ds.frame.iloc[0]["name1"] == "junk"


def test_too_few_columns(tmp_path):
    path = write(tmp_path, """\
        only
        1.0
    """)
    with pytest.raises(ValueError):
        guess_mapping(read_table(path))


# ------------------------------------------------- first row is data, not headers

def test_read_table_without_headers(tmp_path):
    """headers=False keeps the first row as data to plot."""
    path = write(tmp_path, """\
        38,-100
        -25,140
    """)
    frame = read_table(path, headers=False)
    assert list(frame.columns) == ["Column 1", "Column 2"]
    assert len(frame) == 2
    assert frame.iloc[0]["Column 1"] == "38"


def test_headers_look_like_data(tmp_path):
    numeric = read_table(write(tmp_path, "38,-100\n-25,140\n"))
    assert headers_look_like_data(numeric)
    named = read_table(write(tmp_path, "City,Longitude,Latitude\n"
                                       "Austin,-97.7,30.3\n"))
    assert not headers_look_like_data(named)


def test_positional_fallback_swaps_lat_lon_by_value(tmp_path):
    """A headerless lat,lon file imports correctly: values beyond +/-90 in
    the presumed latitude column flip the guess."""
    path = write(tmp_path, """\
        38,-100
        -25,140
    """)
    frame = read_table(path, headers=False)
    mapping = guess_mapping(frame)
    assert mapping.latitude == "Column 1"
    assert mapping.longitude == "Column 2"
    ds = build_dataset(frame, mapping)
    assert ds.frame.iloc[1]["lon"] == pytest.approx(140)
    assert ds.frame.iloc[1]["lat"] == pytest.approx(-25)


# --------------------------------------------------------------- other formats

def test_read_table_tsv(tmp_path):
    path = write(tmp_path, "City\tLongitude\tLatitude\n"
                           "Austin\t-97.7\t30.3\n", name="points.tsv")
    frame = read_table(path)
    assert list(frame.columns) == ["City", "Longitude", "Latitude"]
    assert frame.iloc[0]["Longitude"] == "-97.7"


def test_read_table_sniffs_txt_delimiter(tmp_path):
    path = write(tmp_path, "City;Longitude;Latitude\n"
                           "Austin;-97.7;30.3\n", name="points.txt")
    frame = read_table(path)
    assert list(frame.columns) == ["City", "Longitude", "Latitude"]


def test_read_table_excel(tmp_path):
    pd = pytest.importorskip("pandas")
    pytest.importorskip("openpyxl")
    path = str(tmp_path / "points.xlsx")
    pd.DataFrame({"City": ["Austin"], "Longitude": [-97.7],
                  "Latitude": [30.3]}).to_excel(path, index=False,
                                                sheet_name="Sites")
    assert list_sheets(path) == ["Sites"]
    frame = read_table(path, sheet="Sites")
    assert list(frame.columns) == ["City", "Longitude", "Latitude"]
    ds = build_dataset(frame, guess_mapping(frame), source_path=path)
    assert len(ds) == 1
    assert ds.frame.iloc[0]["lon"] == pytest.approx(-97.7)


def test_read_table_excel_first_row_as_data(tmp_path):
    pd = pytest.importorskip("pandas")
    pytest.importorskip("openpyxl")
    path = str(tmp_path / "raw.xlsx")
    pd.DataFrame([[38, -100], [-25, 140]]).to_excel(path, index=False,
                                                    header=False)
    frame = read_table(path, headers=False)
    assert list(frame.columns) == ["Column 1", "Column 2"]
    assert len(frame) == 2


# ---------------------------------------------------------------- manual entry

def test_build_manual_dataset_lat_lon_lines():
    ds = build_manual_dataset("Pardosa distincta", "38,-100\n-25,140\n")
    assert len(ds) == 2
    assert ds.skipped == []
    assert ds.name_labels == ["Legend"]
    assert set(ds.frame["name1"]) == {"Pardosa distincta"}
    assert ds.frame.iloc[0]["lat"] == pytest.approx(38)
    assert ds.frame.iloc[0]["lon"] == pytest.approx(-100)


def test_build_manual_dataset_lon_lat_order_and_labels():
    ds = build_manual_dataset("Sites", "-100, 38, Site A\n140.0;-25;Site B\n",
                              order="lon,lat")
    assert len(ds) == 2
    assert ds.name_labels == ["Legend", "Label"]
    assert list(ds.frame["name2"]) == ["Site A", "Site B"]
    assert ds.frame.iloc[0]["lon"] == pytest.approx(-100)


def test_build_manual_dataset_dms_and_errors():
    text = "47°36'35\"N, 122°19'59\"W\nnot-a-coordinate\n95, 10\n"
    ds = build_manual_dataset("Mixed", text)
    assert len(ds) == 1
    assert len(ds.skipped) == 2
    assert "line 2" in ds.skipped[0]
    assert "line 3" in ds.skipped[1]
    assert ds.frame.iloc[0]["lat"] == pytest.approx(47 + 36 / 60 + 35 / 3600)


def _taxa(tmp_path):
    return load_csv(write(tmp_path, """\
        Family,Genus,Species,Longitude,Latitude
        Staphylinidae,Eleusis,chapadensis,-68.4,-12.3
        Staphylinidae,Xanthopygus,,-41.2,-18.1
        """))


def test_combine_name_columns_adds_a_joined_name_column(tmp_path):
    dataset = _taxa(tmp_path)
    combined, label = combine_name_columns(dataset, ["Genus", "Species"])
    assert label == "Genus Species"
    assert combined.name_labels == ["Family", "Genus", "Species",
                                    "Genus Species"]
    # Name columns stay name1..nameN ahead of the coordinates.
    assert list(combined.frame.columns) == ["name1", "name2", "name3",
                                            "name4", "lon", "lat"]
    # A blank part is skipped rather than leaving a trailing separator.
    assert list(combined.frame["name4"]) == ["Eleusis chapadensis",
                                             "Xanthopygus"]
    # The dataset it was made from is left alone.
    assert dataset.name_labels == ["Family", "Genus", "Species"]
    assert "name4" not in dataset.frame.columns


def test_combine_name_columns_separator_and_unique_labels(tmp_path):
    dataset = _taxa(tmp_path)
    dashed, label = combine_name_columns(dataset, ["Family", "Genus"], " - ")
    assert label == "Family - Genus"
    assert dashed.frame["name4"].iloc[0] == "Staphylinidae - Eleusis"
    once, _first = combine_name_columns(dataset, ["Genus", "Species"])
    _twice, second = combine_name_columns(once, ["Genus", "Species"])
    assert second == "Genus Species (2)"
    with pytest.raises(ValueError):
        combine_name_columns(dataset, ["Genus", "Subspecies"])


def test_row_numbers_follow_the_file_past_blank_and_multiline_rows(tmp_path):
    # read_csv drops the blank lines and folds the quoted two-line name
    # into one row; the report still names the line in the file.
    path = tmp_path / "points.csv"
    path.write_bytes(b'name,lon,lat\r\na,1,2\r\n\r\n   \r\n'
                     b'"two\r\nlines",3,4\r\nb,xx,3\r\n')
    frame = read_table(str(path))
    mapping = ColumnMapping(longitude="lon", latitude="lat", names=["name"])
    ds = build_dataset(frame, mapping)
    assert len(ds) == 2
    assert ds.skipped == ["row 7: cannot parse longitude 'xx'"]

    frame = read_table(str(path), headers=False)
    mapping = ColumnMapping(longitude="Column 2", latitude="Column 3",
                            names=[], header_row=False)
    assert build_dataset(frame, mapping).skipped[-1].startswith("row 7:")


def test_row_numbers_fall_back_to_position_without_file_lines(tmp_path):
    path = write(tmp_path, """\
        lon,lat
        1,2

        xx,3
    """)
    frame = read_table(path)
    frame.attrs.pop("source_lines")
    mapping = ColumnMapping(longitude="lon", latitude="lat")
    assert build_dataset(frame, mapping).skipped[0].startswith("row 3:")


def _cluster(extra=""):
    rows = "".join(f"Sp,{-88 - i * 0.3:.2f},{14 + i * 0.2:.2f}\n"
                   for i in range(12))
    return "Name,Longitude,Latitude\n" + rows + extra


def test_a_point_missing_its_minus_sign_is_pointed_out(tmp_path):
    from pymappr.files.data_loader import far_points
    path = tmp_path / "pts.csv"
    path.write_text(_cluster("Sp,88.21,15.53\n"), encoding="utf-8")
    ds = load_csv(str(path))
    notes = far_points(ds)
    assert len(notes) == 1
    assert notes[0].startswith("row 14 (15.53, 88.21)")
    assert "opposite sign on its longitude" in notes[0]


def test_a_spread_out_dataset_raises_no_alarm(tmp_path):
    from pymappr.files.data_loader import far_points
    path = tmp_path / "pts.csv"
    path.write_text(_cluster(), encoding="utf-8")
    assert far_points(load_csv(str(path))) == []
    seabirds = load_csv(str(Path(__file__).parent.parent / "sample_data"
                             / "world_seabirds.csv"))
    assert far_points(seabirds) == []


@pytest.mark.parametrize("text, columns", [
    ("Name\nAlpha\nBeta\n", ["Name"]),
    ("Homo sapiens\nMus musculus\n", ["Homo sapiens"]),
    ("name lon lat\nA -100 38\n", ["name", "lon", "lat"]),
    ("name  lon  lat\nA  -100  38\n", ["name", "lon", "lat"]),
    ("Homo sapiens, 38, -100\n", ["Homo sapiens", "38", "-100"]),
    ("Full name|lat, dd|lon, dd\nA b|1|2\n",
     ["Full name", "lat, dd", "lon, dd"]),
    ("name;lat;lon\nA;12,5;45,2\n", ["name", "lat", "lon"]),
])
def test_a_text_file_is_split_on_separators_only(tmp_path, text, columns):
    path = tmp_path / "data.txt"
    path.write_text(text, encoding="utf-8")
    assert list(read_table(str(path)).columns) == columns


@pytest.mark.parametrize("name", ["data.csv", "data.txt"])
def test_an_extra_separator_on_a_later_row_is_passed_over(tmp_path, name):
    path = tmp_path / name
    path.write_text('name,lon,lat\nA,1,2\n\n"B, b",3,4,,\nC,5,6\n',
                    encoding="utf-8")
    frame = read_table(str(path))
    assert frame.to_numpy().tolist() == [["A", "1", "2"], ["B, b", "3", "4"],
                                         ["C", "5", "6"]]
    assert frame.attrs["source_lines"] == [2, 4, 5]


def test_a_value_beyond_the_last_column_is_still_refused(tmp_path):
    path = tmp_path / "data.csv"
    path.write_text("name,lon,lat\nA,1,2\nB,3,4,5\n", encoding="utf-8")
    with pytest.raises(ValueError, match="line 3"):
        read_table(str(path))


@pytest.mark.parametrize("text", [
    "name,lon,lat\rA,1,2\rB,3,4\r",                   # classic Mac
    "name,lon,lat\nA" + "a" * 200_000 + ",1,2\nB,3,4\n",
])
def test_unusual_files_read_as_before(tmp_path, text):
    path = tmp_path / "data.csv"
    path.write_bytes(text.encode())
    assert read_table(str(path))["lat"].tolist() == ["2", "4"]


def test_row_numbers_after_a_quoted_line_break_with_a_space(tmp_path):
    path = tmp_path / "data.csv"
    path.write_text('note,lon,lat\nz, 1,2\n "a\nb",3,4\nc,x,6\n',
                    encoding="utf-8")
    assert read_table(str(path)).attrs["source_lines"] == [2, 3, 5]


def test_combining_columns_keeps_the_row_numbers(tmp_path):
    path = tmp_path / "data.csv"
    path.write_text("Genus,Species,lon,lat\nA,b,1,2\n\nC,d,3,4\n",
                    encoding="utf-8")
    dataset, _label = combine_name_columns(load_csv(str(path)),
                                           ["Genus", "Species"])
    assert dataset.source_rows == [2, 4]


def test_an_unclosed_quote_does_not_swallow_the_rest_of_the_file(tmp_path):
    rows = [f"sp{i},{i},{i}" for i in range(50)]
    rows[10] = '"' + rows[10]
    path = tmp_path / "data.csv"
    path.write_text("name,lon,lat\n" + "\n".join(rows), encoding="utf-8")
    with pytest.raises(ValueError, match="EOF inside string"):
        read_table(str(path))


@pytest.mark.parametrize("text", [
    "name lat lon\nA 38.5N 100.2W\n",
    "name lat lon\nA 38\N{DEGREE SIGN}30'N 100\N{DEGREE SIGN}12'W\n",
    "name lat lon\nA 38.5 \N{MINUS SIGN}100.2\n",
    "name lat lon\nA NA NA\nB 38.5 -100.2\n",
    "A 38.5N 100.2W\nB 1N 2W\n",
])
def test_spaces_separate_coordinates_however_they_are_written(tmp_path, text):
    path = tmp_path / "data.txt"
    path.write_text(text, encoding="utf-8")
    assert read_table(str(path)).shape[1] == 3


def test_a_line_of_spaces_is_blank_in_a_space_separated_file(tmp_path):
    path = tmp_path / "data.txt"
    path.write_text("\nname lon lat\nA 1 2 \n   \nB x 4\nC 3 4\n  \n",
                    encoding="utf-8")
    dataset = load_csv(str(path))
    assert dataset.source_rows == [3, 6]
    assert len(dataset.skipped) == 1 and "row 5" in dataset.skipped[0]
