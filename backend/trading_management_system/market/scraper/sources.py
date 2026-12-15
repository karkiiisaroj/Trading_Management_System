"""Where raw rows come from. Each source returns a list of dicts of strings."""
import csv
import io
import urllib.request
from html.parser import HTMLParser


class SourceError(Exception):
    """The source could not be read. Nothing is imported."""


class CsvFileSource:
    name = "csv-file"

    def __init__(self, path):
        self.path = path

    def fetch(self):
        try:
            with open(self.path, newline="", encoding="utf-8-sig") as handle:
                return list(csv.DictReader(handle))
        except OSError as error:
            raise SourceError(f"Cannot read {self.path}: {error}")


def _download(url, timeout=20, max_bytes=5_000_000):
    request = urllib.request.Request(url, headers={"User-Agent": "TMS-market-import/1.0"})
    try:
        with urllib.request.urlopen(request, timeout=timeout) as response:
            body = response.read(max_bytes + 1)
    except Exception as error:  # network errors, HTTP errors, timeouts
        raise SourceError(f"Download failed for {url}: {error}")
    if len(body) > max_bytes:
        raise SourceError("Download is larger than the allowed size.")
    return body.decode("utf-8-sig", errors="replace")


class CsvUrlSource:
    name = "csv-url"

    def __init__(self, url):
        self.url = url

    def fetch(self):
        return list(csv.DictReader(io.StringIO(_download(self.url))))


class _TableParser(HTMLParser):
    """Collects the first table that has a header row, as a list of rows."""

    def __init__(self):
        super().__init__()
        self.tables, self._row, self._cell, self._in_cell = [], None, [], False

    def handle_starttag(self, tag, attrs):
        if tag == "table":
            self.tables.append([])
        elif tag == "tr" and self.tables:
            self._row = []
        elif tag in ("td", "th") and self._row is not None:
            self._in_cell, self._cell = True, []

    def handle_data(self, data):
        if self._in_cell:
            self._cell.append(data)

    def handle_endtag(self, tag):
        if tag in ("td", "th") and self._in_cell:
            self._row.append(" ".join("".join(self._cell).split()))
            self._in_cell = False
        elif tag == "tr" and self._row is not None and self.tables:
            if self._row:
                self.tables[-1].append(self._row)
            self._row = None


def rows_from_html(html):
    parser = _TableParser()
    parser.feed(html)
    for table in parser.tables:
        if len(table) >= 2:
            header = table[0]
            return [dict(zip(header, line)) for line in table[1:] if len(line) == len(header)]
    raise SourceError("No table with a header row was found on the page.")


class HtmlTableSource:
    """Reads the first HTML table on a page. Column titles are matched by
    market/scraper/rows.py ALIASES; add a title there if your site uses another."""

    name = "html-table"

    def __init__(self, url):
        self.url = url

    def fetch(self):
        return rows_from_html(_download(self.url))


class UploadedCsvSource:
    """A CSV the administrator uploaded in Django Admin."""

    MAX_BYTES = 5_000_000

    def __init__(self, uploaded_file):
        self.file = uploaded_file
        self.name = f"csv-upload: {getattr(uploaded_file, 'name', 'file')}"[:300]

    def fetch(self):
        if getattr(self.file, "size", 0) > self.MAX_BYTES:
            raise SourceError("The file is larger than 5 MB.")
        try:
            text = self.file.read().decode("utf-8-sig")
        except UnicodeDecodeError:
            raise SourceError("The file is not a UTF-8 text/CSV file.")
        return list(csv.DictReader(io.StringIO(text)))
