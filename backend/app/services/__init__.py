"""Application services: reading, generator bridge and MIDI storage.

A service **never commits**: it adds, mutates and flushes, and the router owns
the transaction (one API call, one `db.commit()`). A function that must react
to a duplicate row uses `core.db.insert_or_find` instead of committing and
repeating the insert.
"""
