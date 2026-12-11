import sys
import os
sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), '..')))

import pytest  # type: ignore
import pandas as pd  # type: ignore
import numpy as np  # type: ignore
from io import StringIO
from unittest.mock import patch
import tempfile
from rapidfuzz import fuzz #type: ignore

# Importing functions to test
from datsci.datsci import extract_df, format_db, table_count, read_txt, sh_excel, read_me, similarity

# ===========================
# FIXTURES
# ===========================

@pytest.fixture
def sample_dataframe():
    """Fixture providing a sample DataFrame for testing."""
    return pd.DataFrame({
        "Category": ["A", "B", "A", "C", "B", "A"],
        "Value": [10, 20, 10, 30, 20, 10]
    })

@pytest.fixture
def sample_dataframes():
    """Fixture providing multiple DataFrames and corresponding sheet names for testing sh_excel."""
    dfs = (
        pd.DataFrame({"A": [1, 2, 3], "B": [4, 5, 6]}),
        pd.DataFrame({"X": ["a", "b", "c"], "Y": [True, False, True]})
    )
    sheet_names = ("Sheet1", "Sheet2")
    return dfs, sheet_names

@pytest.fixture
def temp_directory():
    """Fixture creating a temporary directory for test files."""
    with tempfile.TemporaryDirectory() as tmpdir:
        yield tmpdir

@pytest.fixture
def temp_excel_file():
    """Fixture creating a temporary file path for Excel output."""
    with tempfile.NamedTemporaryFile(suffix=".xlsx", delete=False) as tmpfile:
        yield tmpfile.name
    os.remove(tmpfile.name)  # Cleanup after test

# ===========================
# TESTS FOR extract_df
# ===========================

def test_extract_df(sample_dataframe, temp_directory):
    """Test extract_df function with different formats."""
    file_name = "test_file.xlsx"
    extract_df(sample_dataframe, temp_directory, file_name, "excel")
    assert os.path.exists(os.path.join(temp_directory, file_name))

    file_name = "test_file.csv"
    extract_df(sample_dataframe, temp_directory, file_name, "csv")
    assert os.path.exists(os.path.join(temp_directory, file_name))

    with pytest.raises(ValueError):
        extract_df(sample_dataframe, temp_directory, "test_file.xyz", "xyz")

# ===========================
# TESTS FOR read_txt
# ===========================

def test_read_txt(temp_directory):
    """Test reading a text file with tab-separated values."""
    text_file_path = os.path.join(temp_directory, "test_file.txt")
    with open(text_file_path, "w", encoding="utf-8") as f:
        f.write("Column1\tColumn2\nValue1\tValue2\n")

    df = read_txt(text_file_path)
    assert not df.empty
    assert list(df.columns) == ["Column1", "Column2"]

def test_read_txt_non_utf8(temp_directory):
    """Test reading a non-utf-8 (latin-1) encoded text file with several lines."""
    text_file_path = os.path.join(temp_directory, "latin1_file.txt")
    lines = [
        "Col1\tCol2\n",
        "áéíóú\tñÑ\n",
        "foo\tbar\n"
    ]
    with open(text_file_path, "w", encoding="latin-1") as f:
        f.writelines(lines)

    df = read_txt(text_file_path)
    assert not df.empty
    assert list(df.columns) == ["Col1", "Col2"]
    assert "foo" in df["Col1"].values

def test_read_txt_complex_unnamed_and_empty_columns(temp_directory):
    """
    Test that:
    - Empty 'Unnam' columns are dropped,
    - Non-empty 'Unnam' columns are renamed to the following column,
    - Rows where column value == column name are filtered out,
    - Only the correct columns and values remain.
    """
    text_file_path = os.path.join(temp_directory, "complex_unnamed.txt")
    # Creating tab-separated content that fits your use case
    content = (
        "Test 1\tUnnam 1\tValidCol\tUnnam 2\n"
        "a1\t\t\tb1\n"
        "a2\t\t\tb2\n"
        "Test 1\tdata\tdata\t\n"  # To test filtering out rows where value == col name
    )
    with open(text_file_path, "w", encoding="utf-8") as f:
        f.write(content)

    df = read_txt(text_file_path)

    # 'Unnam 1' is empty, should be dropped
    assert 'Unnam 1' not in df.columns

    # 'Unnam 2' is non-empty and next col 'ValidCol' is empty,
    # so 'Unnam 2' should be renamed to 'ValidCol' and 'ValidCol' dropped,
    # resulting in no 'ValidCol' column but renamed 'Unnam 2' column named 'ValidCol'
    assert 'ValidCol' in df.columns
    assert 'Unnam 2' not in df.columns

    # Filtered out rows where column value equals column name (e.g., "Test 1" in "Test 1" col)
    assert not (df['Test 1'] == 'Test 1').any()

    # Validate some values remain
    assert 'a1' in df['Test 1'].values
    assert 'b1' in df['ValidCol'].values

def _write_spool(temp_directory, lines, name="spool.txt", encoding="utf-8"):
    path = os.path.join(temp_directory, name)
    with open(path, "w", encoding=encoding, newline="") as f:
        f.write("\r\n".join(lines))
    return path

SPOOL_LINES = [
    "Report title line",
    "",
    "Material\tText\tQty\tAmount",
    "M001\tWidget\t5\t10.5",
    "M002\tBolt\twith tab\t3\t2.0",   # tab inside the Text field -> 5 fields
    "M003\tNut\t7\t1.0\t\t",          # trailing tabs only
    "-----------------",
    "Material\tText\tQty\tAmount",      # repeated page header
    "M004\tScrew\t1\t9.9",
]

def test_read_txt_extra_field_merged(temp_directory):
    """A line with one field too many no longer raises; the extra is merged into merge_into."""
    path = _write_spool(temp_directory, SPOOL_LINES)
    with pytest.warns(UserWarning, match="1 line"):
        df = read_txt(path, rows=2, merge_into="Text")

    assert list(df.columns) == ["Material", "Text", "Qty", "Amount"]
    assert list(df["Material"]) == ["M001", "M002", "M003", "M004"]
    assert df.loc[df["Material"] == "M002", "Text"].iloc[0] == "Bolt with tab"
    assert df.loc[df["Material"] == "M002", "Qty"].iloc[0] == 3
    assert len(df.attrs["bad_lines"]) == 1

def test_read_txt_headers_separators_removed_and_numeric(temp_directory):
    """Repeated headers and separator lines are dropped and numbers come back numeric."""
    path = _write_spool(temp_directory, SPOOL_LINES)
    with pytest.warns(UserWarning):
        df = read_txt(path, rows=2, merge_into="Text")

    assert not (df["Material"] == "Material").any()
    assert not df["Material"].astype(str).str.startswith("---").any()
    assert pd.api.types.is_numeric_dtype(df["Qty"])
    assert pd.api.types.is_numeric_dtype(df["Amount"])

def test_read_txt_trailing_tabs_only_no_warning(temp_directory):
    """Extra empty fields at the end of a line are silently ignored."""
    import warnings as _w
    path = _write_spool(temp_directory, ["A\tB", "1\t2\t\t", "3\t4"])
    with _w.catch_warnings():
        _w.simplefilter("error")
        df = read_txt(path)
    assert list(df.columns) == ["A", "B"]
    assert len(df) == 2
    assert df.attrs["bad_lines"] == []

def test_read_txt_on_extra_modes(temp_directory):
    """truncate, drop and error options behave as documented."""
    path = _write_spool(temp_directory, SPOOL_LINES)

    with pytest.warns(UserWarning):
        df = read_txt(path, rows=2, on_extra="truncate")
    assert df.loc[df["Material"] == "M002", "Text"].iloc[0] == "Bolt"

    with pytest.warns(UserWarning):
        df = read_txt(path, rows=2, on_extra="drop")
    assert "M002" not in df["Material"].values
    assert len(df) == 3

    with pytest.raises(pd.errors.ParserError):
        read_txt(path, rows=2, on_extra="error")

    with pytest.raises(ValueError):
        read_txt(path, rows=2, on_extra="nonsense")

def test_read_txt_merge_into_unknown_column(temp_directory):
    path = _write_spool(temp_directory, SPOOL_LINES)
    with pytest.raises(ValueError, match="not found in header"):
        read_txt(path, rows=2, merge_into="DoesNotExist")

def test_read_txt_cp1252_and_bom(temp_directory):
    """Windows-1252 files and UTF-8 files with a BOM are both decoded correctly."""
    cp_path = _write_spool(temp_directory, ["Col1\tCol2", "Café\t€5", "foo\tbar"],
                           name="cp1252.txt", encoding="cp1252")
    df = read_txt(cp_path)
    assert "Café" in df["Col1"].values
    assert "€5" in df["Col2"].values

    bom_path = _write_spool(temp_directory, ["Col1\tCol2", "x\ty"],
                            name="bom.txt", encoding="utf-8-sig")
    df = read_txt(bom_path)
    assert list(df.columns) == ["Col1", "Col2"]

def test_decode_helper_not_exposed():
    """The encoding helper is internal and must not be reachable from the library."""
    import datsci
    import datsci.datsci as module
    for name in ("decode", "_decode"):
        assert not hasattr(module, name)
        assert not hasattr(datsci, name)

# ===========================
# TEST FOR LEADING/TRAILING SPACES IN COLUMN NAMES
# ===========================

def test_column_names_no_leading_or_trailing_spaces(sample_dataframe):
    """Ensure no column names contain leading or trailing whitespace."""
    assert all(col == col.strip() for col in sample_dataframe.columns)


def test_column_names_stripped():
    """Ensure stripping logic correctly cleans column names."""
    df = pd.DataFrame({"  A  ": [1], " B": [2], "C ": [3]})
    cleaned = [col.strip() for col in df.columns]
    df.columns = cleaned
    assert all(col == col.strip() for col in df.columns)

# ===========================
# TESTS FOR format_db
# ===========================

def test_format_db(sample_dataframe):
    """Test format_db function for duplicate removal and blank handling."""
    formatted_df = format_db(sample_dataframe, dupl=True)
    assert len(formatted_df) < len(sample_dataframe)  # Duplicates removed

    formatted_df = format_db(sample_dataframe, blnk=True)
    assert not formatted_df.isnull().any().any()  # No blanks should remain

# ===========================
# TESTS FOR table_count
# ===========================

def test_table_count(sample_dataframe):
    """Test table_count function for valid category counting."""
    count_df = table_count(sample_dataframe, "Category")
    assert "Categories" in count_df.columns
    assert "Count" in count_df.columns
    assert "Count (%)" in count_df.columns

    assert len(count_df) == len(sample_dataframe["Category"].unique()) + 1  # Unique categories + total

    with pytest.raises(ValueError):
        table_count(sample_dataframe, "NonExistentColumn")  # Column doesn't exist

    with pytest.raises(ValueError):
        table_count(sample_dataframe, 123)  # Column name is not a string

# ===========================
# TESTS FOR sh_excel
# ===========================

def test_sh_excel_default_path(sample_dataframes, temp_excel_file):
    """Test saving an Excel file with a default file path (no directory)."""
    dfs, sheet_names = sample_dataframes
    sh_excel(dfs, sheet_names, temp_excel_file)

    assert os.path.exists(temp_excel_file)

    with pd.ExcelFile(temp_excel_file) as xls:
        assert set(xls.sheet_names) == set(sheet_names)

def test_sh_excel_with_directory(sample_dataframes, temp_directory):
    """Test saving an Excel file inside a specified directory."""
    dfs, sheet_names = sample_dataframes
    file_name = "test_output.xlsx"

    sh_excel(dfs, sheet_names, file_name, directory=temp_directory)

    expected_path = os.path.join(temp_directory, file_name)
    assert os.path.exists(expected_path)

    with pd.ExcelFile(expected_path) as xls:
        assert set(xls.sheet_names) == set(sheet_names)

def test_sh_excel_missing_extension(sample_dataframes, temp_directory):
    """Test that file_name without .xlsx gets corrected."""
    dfs, sheet_names = sample_dataframes
    file_name = "test_output"  # No .xlsx

    sh_excel(dfs, sheet_names, file_name, directory=temp_directory)

    expected_path = os.path.join(temp_directory, "test_output.xlsx")
    assert os.path.exists(expected_path)

def test_sh_excel_invalid_inputs(sample_dataframes, temp_excel_file):
    """Test error handling for invalid inputs in sh_excel."""
    dfs, sheet_names = sample_dataframes

    # Mismatched dfs and sheet_names lengths
    with pytest.raises(ValueError, match="must have the same length"):
        sh_excel(dfs, ("Sheet1",), temp_excel_file)

    # Non-list/tuple inputs
    with pytest.raises(ValueError, match="must be of type tuple or list"):
        sh_excel("not_a_list", sheet_names, temp_excel_file)

    with pytest.raises(ValueError, match="must be of type tuple or list"):
        sh_excel(dfs, "not_a_list", temp_excel_file)

    # Non-DataFrame elements in dfs
    with pytest.raises(ValueError, match="Each element in 'dfs' must be a pandas DataFrame"):
        sh_excel([1, 2, 3], sheet_names, temp_excel_file)

def test_print_readme():

    read_me()

def test_read_me_prints_all_functions(capsys, tmp_path, monkeypatch):
    """read_me prints the full docs from any working directory and documents every public function."""
    import inspect
    import datsci.datsci as module

    monkeypatch.chdir(tmp_path)  # README.md must not be looked up in the working directory
    read_me()
    out = capsys.readouterr().out

    assert "not found" not in out
    public = [name for name, obj in inspect.getmembers(module, inspect.isfunction)
              if obj.__module__ == module.__name__ and not name.startswith("_")]
    assert public
    for name in public:
        assert f"{name}(" in out, f"{name} is not documented in datsci/README.md"
    assert "merge_into" in out and "on_extra" in out

def test_packaged_readme_matches_root_readme():
    """The README shipped with the package and the repository README stay identical."""
    root = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
    with open(os.path.join(root, "README.md"), encoding="utf-8") as f1, \
         open(os.path.join(root, "datsci", "README.md"), encoding="utf-8") as f2:
        assert f1.read() == f2.read()

# ===========================
# TESTS FOR similarity
# ===========================

def test_similarity_basic():
    a = ["hello world", "foo bar"]
    b = ["hello world", "bar foo"]
    result = similarity(a, b)
    assert len(result) == 2
    assert result[0] == 100  # Exact match
    assert result[1] > 75     # Partial and token ratios should yield high similarity

def test_similarity_empty_lists():
    assert similarity([], []) == []

def test_similarity_mismatched_lengths():
    with pytest.raises(ValueError, match="Length of both lists are not the same"):
        similarity(["a"], ["a", "b"])

def test_similarity_typo():
    a = ["hello world"]
    b = ["helloo world"]
    result = similarity(a, b)
    assert len(result) == 1
    assert 85 <= result[0] < 100  # Close match, not perfect

# ===========================
# RUN TESTS
# ===========================

if __name__ == "__main__":
    pytest.main()
