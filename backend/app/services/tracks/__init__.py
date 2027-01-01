"""Track rows: reading the single table, preview lifecycle, names.

`services.tracks` stays the public name (the API, `services.feed` and the tests
import it). The package is split by responsibility and re-exports the surface
here:

  * `reads` — the library, the liked list, the catalog sample and the feed's
    batch lookup; no writes, no commit;
  * `previews` — the drafts that belong to no listing: the newest-only rule and
    the TTL sweep;
  * `naming` — the download attachment name and the default generated title.
"""

from __future__ import annotations

from .naming import default_title, download_name
from .previews import DRAFT_TTL, cleanup_drafts, discard_drafts
from .reads import (
    CatalogFilters,
    catalog_facets,
    count_liked,
    count_owned,
    fetch_rows,
    find_any,
    list_catalog,
    list_liked,
    list_mine,
)

__all__ = [
    "CatalogFilters",
    "DRAFT_TTL",
    "catalog_facets",
    "cleanup_drafts",
    "count_liked",
    "count_owned",
    "default_title",
    "discard_drafts",
    "download_name",
    "fetch_rows",
    "find_any",
    "list_catalog",
    "list_liked",
    "list_mine",
]
