"""Tables for a spreadsheet."""
import csv


def write(file, rows):
    """Write rows of text. A name from outside could be =CMD(...), which a spreadsheet would run, so such text gets a quote in front."""
    csv.writer(file).writerows([f"'{c}" if str(c)[:1] in tuple("=+-@\t\r") else c for c in row] for row in rows)


def read(lines):
    """The rows that write() made, with the text as it was."""
    for row in csv.reader(lines):
        yield [c[1:] if c[:1] == "'" and c[1:2] in tuple("=+-@\t\r") else c for c in row]
