"""Loads the archived Zone I1 flushing reports into the database. Run by the maintainer, never by the app.

catalog: which catalog rows load and how they link to batches (plain Python).
pdf: page text, word positions and images from the archived PDFs (PyMuPDF, a dev dependency).
store: writes them to the database as the owner role, keeping the ids of rows already there.
"""
