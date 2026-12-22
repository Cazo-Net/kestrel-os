"""Tables for a spreadsheet."""
import csv


def write(file, rows):
    """Write rows of text. A name from outside could be =CMD(...), which a spreadsheet would run, so such text gets a quote in front."""
    csv.writer(file).writerows([f"'{c}" if str(c)[:1] in tuple("=+-@\t\r") else c for c in row] for row in rows)
