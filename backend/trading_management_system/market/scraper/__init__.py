"""Market-data import pipeline: fetch -> parse -> validate -> upsert.

Safety rules (BR-M): a failed download changes nothing; bad rows are skipped and
reported; unknown symbols are never created; if too many rows are bad the whole
run is aborted and nothing is written.
"""
