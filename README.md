# DatSci

**DatSci** is a personal Python project aimed at automating recurring day-to-day data tasks performed at work.

The library is designed to support common data workflows, including:

- fetching data
- processing data
- analyzing data
- cleansing data
- exporting data

This project will continue to evolve as new use cases appear and additional recurring tasks are identified.

## Contributing

Contributions are welcome.

If you would like to contribute:

1. Create a new branch from `develop`
2. Make your changes in your own branch
3. Open a pull request into `develop`

Please avoid pushing directly to `main`.

Suggested branch naming:

- `feature/issue-id-short-description`
- `fix/issue-id-short-description`
- `docs/issue-id-short-description`

Examples:

- `feature/42-add-read-txt-options`
- `fix/15-handle-empty-files`
- `docs/8-update-readme`

## Branching Strategy

This repository follows a simple branching model:

- `main` → stable, release-ready code
- `develop` → active development branch
- `feature/*` → short-lived branches for each feature, fix, or documentation update (created from `develop`)

Recommended flow:

1. Create a feature branch from `develop`
2. Open a pull request into `develop`
3. Merge into `develop` after review
4. Merge `develop` into `main` once the code is stable

## Documentation

The full documentation for all functions can also be printed in the console by running:

```python
from datsci import read_me
read_me()
```

## Functions

### 1. `extract_df(file, directory, filename, ext)`

Exports a DataFrame into different file formats.

**Parameters:**

- **`file`**: DataFrame to export
- **`directory`**: destination directory. If not provided, the file is exported to the same directory where the script is located
- **`filename`**: name of the exported file
- **`ext`**: output file format. Supported values:
  - `excel`
  - `parquet`
  - `csv`
  - `txt`

---

### 2. `read_txt(directory, rows=0, sep="\t", strip_quotes=True, merge_into=None, on_extra="merge")`

Reads `.txt` files, especially files exported from SAP spool requests, into a DataFrame.

It detects the file encoding (UTF-8, UTF-8 with BOM, cp1252, latin-1), removes the page headers that SAP repeats on every page and separator lines such as `-----`, fixes misaligned `Unnamed` columns, and converts numeric columns back to numbers.

**Parameters:**

- **`directory`**: path to the `.txt` file
- **`rows`**: number of lines to skip before the header line. Optional. Default is `0`
- **`sep`**: field separator. Optional. Default is a tab (`"\t"`)
- **`strip_quotes`**: remove `"` and `'` characters before reading. Optional. Default is `True`
- **`merge_into`**: column (name or position) that receives the extra fields when a line has more fields than the header, for example a free-text column that sometimes contains a tab. Optional. Default is the last column
- **`on_extra`**: what to do with lines that have more fields than the header. Extra empty fields at the end of a line are always ignored. Supported values:
  - `merge`: join the extra fields into `merge_into` (default, no data is lost)
  - `truncate`: keep only as many fields as the header has
  - `drop`: skip the line
  - `error`: raise an error

Lines that needed fixing are listed in `df.attrs["bad_lines"]`, and a warning says how many there were.

**Example:**

```python
df = read_txt("spool.txt", rows=3, merge_into="Description")
df.attrs["bad_lines"]  # lines that had extra fields
```

---

### 3. `format_db(df, dupl=False, dupl_subs=False, blnk=False, type=False)`

Formats and cleans a DataFrame.

**Parameters:**

- **`df`**: DataFrame to clean
- **`dupl`**: remove duplicate rows if `True`. Default is `False`
- **`dupl_subs`**: remove duplicates based on a specific column name. Default is `False`
- **`blnk`**: remove blank rows if `True`. Default is `False`
- **`type`**: automatically detect data types if `True`. Default is `False`

---

### 4. `table_count(df, column)`

Creates a summary table based on a selected column in a DataFrame.

**Parameters:**

- **`df`**: DataFrame to summarize
- **`column`**: column used as the basis for the summary

---

### 5. `sh_excel(dfs, sheet_names, file_name, directory=False)`

Exports multiple DataFrames into a single Excel file, with each DataFrame stored in a different sheet.

**Parameters:**

- **`dfs`**: list or tuple of DataFrames to save
- **`sheet_names`**: list of sheet names
- **`file_name`**: name of the output Excel file, with or without the `.xlsx` extension
- **`directory`**: optional destination directory. Default is `False`

---

### 6. `similarity(a, b)`

Compares two lists of strings pair by pair and returns a similarity score from `0` to `100` for each pair.

The score is the average of four fuzzy-matching measures from `rapidfuzz`: ratio, partial ratio, token sort ratio and token set ratio. Identical strings score `100`.

**Parameters:**

- **`a`**: first list of strings
- **`b`**: second list of strings, the same length as `a`. A `ValueError` is raised if the lengths differ

**Example:**

```python
similarity(["hello world", "foo bar"], ["hello world", "bar foo"])
# [100.0, 75.7...]
```

---

### 7. `read_me()`

Prints this documentation in the console, including every function listed above.

## Notes

This is an open-source project. Feel free to try it, suggest improvements, or open a pull request.