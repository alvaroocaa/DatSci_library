import os
import pandas as pd # type: ignore
import numpy as np # type: ignore
import openpyxl # type: ignore
import xlsxwriter # type: ignores
import chardet # type:ignore
import csv
import io
import warnings
from rapidfuzz import fuzz #type: ignore

def extract_df(file, directory, filename, ext):
    try:
        # Create directory if it doesn't exist
        os.makedirs(directory, exist_ok=True)

    except Exception as e:
        raise ValueError(f"Directory creation failed: {ext}")

    try:
        # Check for supported file extensions
        if ext == 'excel':
            path = os.path.join(directory, filename)
            file.to_excel(path)

        elif ext == 'parquet':
            path = os.path.join(directory, filename)
            file.to_parquet(path)
        
        elif ext == 'csv':
            path = os.path.join(directory, filename)
            file.to_csv(path)

        elif ext == 'txt':
            path = os.path.join(directory, filename)
            # Assuming there is a `to_txt` method or alternative code for saving txt
            file.to_csv(path, sep='\t')  # Temporary workaround if `to_txt` is not implemented

        else:
            # Raise ValueError if the extension is unsupported
            raise ValueError(f"Unsupported file format: {ext}")

    except Exception as e:
        print(f"Couldn't save successfully! Error: {e}")
        raise  # Re-raise the exception to ensure it's handled properly

def read_txt(directory, rows=0, sep="\t", strip_quotes=True,
             merge_into=None, on_extra="merge", **kwargs):
    """
    Read a tab-separated SAP spool export into a DataFrame.

    Parameters
    ----------
    directory : str | Path
        Path to the .txt file.
    rows : int
        Number of lines to skip before the header line.
    sep : str
        Field separator (SAP spool exports are normally tab-separated).
    strip_quotes : bool
        Remove " and ' characters from the text before parsing.
    merge_into : str | int | None
        Column (name or position) that absorbs extra fields when a line has
        more fields than the header, e.g. a free-text column that sometimes
        contains a tab. If None, extras are merged into the last column.
    on_extra : {'merge', 'truncate', 'drop', 'error'}
        What to do with lines that have more fields than the header:
        - 'merge'   : join the extra fields into `merge_into` (default, no data lost)
        - 'truncate': keep only the first N fields
        - 'drop'    : skip the line
        - 'error'   : raise a pandas ParserError

    Lines that needed fixing are listed in df.attrs['bad_lines'] and a warning is issued.
    """
    if on_extra not in ("merge", "truncate", "drop", "error"):
        raise ValueError("on_extra must be one of 'merge', 'truncate', 'drop', 'error'")

    def decode(raw):
        # Internal helper, intentionally not exposed at module level.
        # UTF-8 first (strips a BOM), then chardet's guess, then Windows/Latin fallbacks.
        try:
            return raw.decode("utf-8-sig")
        except UnicodeDecodeError:
            pass
        guess = (chardet.detect(raw[:200_000]) or {}).get("encoding")
        for enc in filter(None, [guess, "cp1252", "latin-1"]):
            try:
                return raw.decode(enc)
            except (UnicodeDecodeError, LookupError):
                continue
        return raw.decode("latin-1", errors="replace")

    with open(directory, "rb") as file:
        text = decode(file.read())

    if strip_quotes:
        text = text.replace('"', '').replace("'", '')

    # Normalise line endings (SAP sometimes mixes \r\n and \r)
    text = text.replace("\r\n", "\n").replace("\r", "\n")

    lines = text.split("\n")

    # Header = first non-blank line after the skipped rows
    header_idx = rows
    while header_idx < len(lines) and not lines[header_idx].strip():
        header_idx += 1
    if header_idx >= len(lines):
        raise ValueError(f"No header line found after skipping {rows} row(s)")
    header_fields = lines[header_idx].split(sep)
    n_cols = len(header_fields)

    if isinstance(merge_into, str):
        stripped = [c.strip() for c in header_fields]
        if merge_into.strip() not in stripped:
            raise ValueError(f"merge_into={merge_into!r} not found in header: {stripped}")
        merge_idx = stripped.index(merge_into.strip())
    elif isinstance(merge_into, int):
        merge_idx = merge_into
    else:
        merge_idx = n_cols - 1

    bad_lines = []

    def fix_line(fields):
        # Returns the line's fields cut to n_cols, or None to skip the line
        # Extra empty fields at the end are just stray tabs: drop them
        while len(fields) > n_cols and not fields[-1].strip():
            fields = fields[:-1]
        if len(fields) <= n_cols:   # short lines are padded with NaN by pandas
            return fields

        bad_lines.append(fields)

        if on_extra == "drop":
            return None
        if on_extra == "truncate":
            return fields[:n_cols]
        if on_extra == "error":
            raise pd.errors.ParserError(
                f"Expected {n_cols} fields, saw {len(fields)}: {fields}")

        # 'merge': the extra fields most likely come from a tab inside the text
        # of column merge_idx, so join them back together there
        n_extra = len(fields) - n_cols
        merged = " ".join(fields[merge_idx:merge_idx + n_extra + 1])
        return fields[:merge_idx] + [merged] + fields[merge_idx + n_extra + 1:]

    data_lines = []
    for line in lines[header_idx + 1:]:
        fields = fix_line(line.split(sep))
        if fields is not None:
            data_lines.append(sep.join(fields))

    df = pd.read_csv(
        io.StringIO("\n".join([lines[header_idx]] + data_lines)),
        sep=sep,
        quoting=csv.QUOTE_NONE,     # a stray quote can't swallow tabs or newlines
        index_col=False,
        skip_blank_lines=True,
    )

    if bad_lines:
        warnings.warn(
            f"read_txt: {len(bad_lines)} line(s) had more than {n_cols} fields "
            f"and were handled with on_extra={on_extra!r}. "
            f"Inspect them with df.attrs['bad_lines'].",
            stacklevel=2,
        )

    # Change all column names to stripped (delete trailing or leading spaces)
    df.columns = df.columns.str.strip()

    # Remove repeated page headers (SAP repeats the header on every page)
    for col in df.columns:
        if 'Unna' not in col and not df[col].isna().all():
            df = df[df[col].astype(str).str.strip() != col]
            break

    # Drop rows that are empty or only separator characters like '-----'
    if len(df):
        as_str = df.astype("string").fillna("").apply(lambda s: s.str.strip())
        is_sep = as_str.apply(lambda s: s.str.fullmatch(r"[-=_|*]*")).all(axis=1)
        df = df[~is_sep.astype(bool)]

    i = 0
    while i < len(df.columns):
        col = df.columns[i]

        # Case 1: Drop empty 'Unna' columns
        if 'Unna' in col and df[col].isna().all():
            df = df.iloc[:, [j for j in range(len(df.columns)) if j != i]]
            continue

        # Case 2: named column is empty but the next 'Unna' column holds the data
        if 'Unna' not in col and df[col].isna().all() and i + 1 < len(df.columns):
            next_col = df.columns[i + 1]
            if 'Unna' in next_col and not df[next_col].isna().all():
                # Positional rename/drop: safe even with duplicate column names
                cols = list(df.columns)
                cols[i + 1] = col
                df.columns = cols
                df = df.iloc[:, [j for j in range(len(cols)) if j != i]]
                continue

        i += 1

    # Re-infer numeric columns now that header and separator rows are gone
    df = df.reset_index(drop=True)
    for c in df.columns:
        if not pd.api.types.is_numeric_dtype(df[c]):
            converted = pd.to_numeric(df[c], errors="coerce")
            if converted.notna().sum() == df[c].notna().sum():
                df[c] = converted

    df.attrs["bad_lines"] = bad_lines
    return df

def format_db(df, **kwargs):

    dupl = kwargs.get('dupl', False)
    dupl_subs = kwargs.get('dupl_subs', False)
    blnk = kwargs.get('blnk', False)
    type = kwargs.get('type', False)
    
    if dupl:
        df = df.drop_duplicates()

    if dupl_subs:
        df = df.drop_duplicates(subset=[dupl_subs])
    
    if blnk:
        df = df.dropna(how='all')

    if type:
        df = df.convert_dtypes()

    return df
    
def table_count(df, column):

    # Check if df is a pandas DataFrame
    if not isinstance(df, pd.DataFrame):
        raise ValueError("The 'df' parameter must be a pandas DataFrame.")
    
    # Ensure 'column' is a string (the name of the column to filter by)
    if not isinstance(column, str):
        raise ValueError("The 'column' parameter must be a string representing the column name.")
    
    # Check if the specified column exists in the dataframe
    if column not in df.columns:
        raise ValueError(f"The specified column '{column}' does not exist in the dataframe.")
    
    categories = pd.unique(df[column])

    # Check if categories is empty
    if len(categories.tolist()) == 0:
        raise ValueError("The 'categories' list cannot be empty.")
    
    categories = categories.tolist()
    
    # Initialize lists to store counts and percentages
    Count_list = []
    Count_list_xcent = []

    # Iterate through each category to count occurrences
    for cat in categories:
        if pd.isna(cat): 
            df_filtered = df[df[column].isna()]
        else:
            df_filtered = df[df[column] == cat]
        
        Count_list.append(len(df_filtered))
        Count_list_xcent.append(len(df_filtered) / len(df) * 100)  # Convert to percentage

    # Add the total category
    categories.append('Total')
    Count_list.append(len(df))  # Total count
    Count_list_xcent.append(100)  # Total percentage is always 100%

    # Create a new DataFrame with the results
    return_df = pd.DataFrame({
        'Categories': categories,
        'Count': Count_list,
        'Count (%)': Count_list_xcent
    })

    return return_df

def sh_excel(dfs, sheet_names, file_name, **kwargs):

    directory = kwargs.get('directory', False)

    if not all(isinstance(arg, (tuple, list)) for arg in (dfs, sheet_names)):
        raise ValueError("'dfs' and 'sheet_names' input parameters must be of type tuple or list")
        
    if not all(isinstance(df, pd.DataFrame) for df in dfs):
        raise ValueError("Each element in 'dfs' must be a pandas DataFrame.")

    if len(dfs) != len(sheet_names):
        raise ValueError("'dfs' and 'sheet_names' must have the same length")

    if not all(isinstance(name, str) for name in sheet_names):
        raise ValueError("Each element in 'sheet_names' must be a string.")
    
    if not file_name.lower().endswith(".xlsx"):
        file_name += ".xlsx"

    if directory and isinstance(directory, str):
        file_name = os.path.join(directory, file_name)

    with pd.ExcelWriter(file_name, engine='xlsxwriter') as writer:
        for df, sheet_name in zip(dfs, sheet_names):
            if not isinstance(df, pd.DataFrame):
                raise ValueError("Each element in 'dfs' must be a pandas DataFrame")
            writer.book.use_zip64()  
            df.to_excel(writer, sheet_name=sheet_name, index=False)

    print(f"Excel file '{file_name}' saved successfully!")
    
def read_me():
    """Print the full documentation of the library (the packaged README.md)."""
    # Look next to this module, so it works from any working directory and
    # after a pip install, not only from the repository root
    path = os.path.join(os.path.dirname(os.path.abspath(__file__)), "README.md")
    try:
        with open(path, "r", encoding="utf-8") as file:
            content = file.read()
    except FileNotFoundError:
        print(f"README.md not found at {path}.")
        return
    except Exception as e:
        print(f"Error reading README.md: {e}")
        return

    # Make the Markdown easier to read in a console
    fixed_content = (content.replace('\u00A0', ' ')
                            .replace('**', '')
                            .replace('`', ''))
    print(fixed_content)

def similarity(a, b):

    if len(a) != len(b):
        raise ValueError(f"Length of both lists are not the same: {len(a)} != {len(b)}")
    
    else:
        return_list = []

        for x, y in zip(a,b):

            ratio = fuzz.ratio(x, y)
            partial_ratio = fuzz.partial_ratio(x, y)
            sort_ratio = fuzz.token_sort_ratio(x, y)
            set_ratio = fuzz.token_set_ratio(x, y)

            return_list.append((ratio + partial_ratio + sort_ratio + set_ratio) / 4)

    return return_list