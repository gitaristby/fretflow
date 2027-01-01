"""Reading tracks: the catalog sample, the caller's library, likes, one track.

Every listing mode is one reader plus one row in `_READERS`, so a mode cannot
inherit another mode's filters, paging or session rules.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass, fields
from typing import Annotated

from fastapi import Depends, Query
from sqlalchemy.orm import Session as OrmSession

from ...core.db import get_db
from ...core.error_codes import ErrorCode
from ...core.errors import ApiError, validation_detail
from ...models.user import User
from ...schemas.track import CatalogFacets, TrackOut, TrackPage
from ...services import access, generator
from ...services import tracks as tracks_service
from ..deps import get_optional_user
from ..serializers import track_out_with_state, track_page
from ._router import router


@dataclass(frozen=True)
class ListingQuery:
    """Everything a listing reader may use: paging, filters and the viewer."""

    db: OrmSession
    viewer: User | None
    limit: int
    offset: int
    key: str | None
    mode: str | None
    bpm_min: int | None
    bpm_max: int | None
    strings: list[int] | None


def _catalog_filters(query: ListingQuery) -> tracks_service.CatalogFilters:
    if (
        query.bpm_min is not None
        and query.bpm_max is not None
        and query.bpm_min > query.bpm_max
    ):
        raise ApiError(
            422,
            ErrorCode.VALIDATION_ERROR,
            details=[validation_detail("bpm", "out_of_range")],
        )
    return tracks_service.CatalogFilters(
        key=query.key or None,
        mode=query.mode or None,
        bpm_min=query.bpm_min,
        bpm_max=query.bpm_max,
        strings=tuple(dict.fromkeys(query.strings or [])),
    )


# Everything `ListingQuery` carries that is a *filter* instead of paging or the
# session. It is derived from the dataclass, so a new filter column cannot be
# forgotten by a private listing.
_PAGING_FIELDS = frozenset({"db", "viewer", "limit", "offset"})
_FILTER_FIELDS = tuple(
    item.name for item in fields(ListingQuery) if item.name not in _PAGING_FIELDS
)


def _reject_filters(query: ListingQuery) -> None:
    """Filters belong to the catalog; a private listing rejects them."""
    if any(getattr(query, name) is not None for name in _FILTER_FIELDS):
        raise ApiError(400, ErrorCode.UNSUPPORTED_FILTER)


def _read_catalog(query: ListingQuery) -> TrackPage:
    """Public sample: no pages, no session, filters are the whole point."""
    if query.offset != 0:
        # The catalog is a random sample, not a stable paged list.
        raise ApiError(400, ErrorCode.UNSUPPORTED_OFFSET)
    filters = _catalog_filters(query)
    rows, total = tracks_service.list_catalog(
        query.db, filters=filters, limit=query.limit
    )
    return track_page(
        query.db,
        rows,
        viewer=query.viewer,
        total=total,
        limit=query.limit,
        offset=0,
    )


def _read_mine(query: ListingQuery) -> TrackPage:
    """The caller's own library: private, paged, no filters.

    A guest is refused before the filter check, since the whole listing is
    private.
    """
    if query.viewer is None:
        raise ApiError(401, ErrorCode.UNAUTHORIZED)
    _reject_filters(query)
    rows, total = tracks_service.list_mine(
        query.db, owner_id=query.viewer.id, limit=query.limit, offset=query.offset
    )
    return track_page(
        query.db,
        rows,
        viewer=query.viewer,
        total=total,
        limit=query.limit,
        offset=query.offset,
    )


def _read_liked(query: ListingQuery) -> TrackPage:
    """Tracks the caller liked, most recently liked first.

    Likes on one's own tracks count too, and the owner of a track does not
    matter. Like `scope=mine`, this is private and paged without filters; a
    guest is refused before the filter check, since a like needs an account.
    """
    if query.viewer is None:
        raise ApiError(401, ErrorCode.UNAUTHORIZED)
    _reject_filters(query)
    rows, total = tracks_service.list_liked(
        query.db, user_id=query.viewer.id, limit=query.limit, offset=query.offset
    )
    return track_page(
        query.db,
        rows,
        viewer=query.viewer,
        total=total,
        limit=query.limit,
        offset=query.offset,
    )


# One reader per `scope`: a new mode is a function plus a row here, so it cannot
# inherit another mode's filters, paging or session rules. An unknown scope must
# not pretend to be an empty tab.
_READERS: dict[str, Callable[[ListingQuery], TrackPage]] = {
    "catalog": _read_catalog,
    "liked": _read_liked,
    "mine": _read_mine,
}


@router.get("", response_model=TrackPage)
def list_tracks(
    scope: Annotated[str, Query()] = "mine",
    limit: Annotated[int, Query(ge=1, le=100)] = 20,
    offset: Annotated[int, Query(ge=0)] = 0,
    key: Annotated[str | None, Query(max_length=32)] = None,
    mode: Annotated[str | None, Query(max_length=32)] = None,
    bpm_min: Annotated[
        int | None, Query(ge=generator.MIN_BPM, le=generator.MAX_BPM)
    ] = None,
    bpm_max: Annotated[
        int | None, Query(ge=generator.MIN_BPM, le=generator.MAX_BPM)
    ] = None,
    strings: Annotated[list[int] | None, Query()] = None,
    viewer: User | None = Depends(get_optional_user),
    db: OrmSession = Depends(get_db),
) -> TrackPage:
    """One listing mode chosen by `scope`; each mode validates its own params."""
    reader = _READERS.get(scope)
    if reader is None:
        raise ApiError(400, ErrorCode.UNSUPPORTED_SCOPE)
    return reader(
        ListingQuery(
            db=db,
            viewer=viewer,
            limit=limit,
            offset=offset,
            key=key,
            mode=mode,
            bpm_min=bpm_min,
            bpm_max=bpm_max,
            strings=strings,
        )
    )


@router.get("/catalog/facets", response_model=CatalogFacets)
def catalog_facets(db: OrmSession = Depends(get_db)) -> CatalogFacets:
    return CatalogFacets(**tracks_service.catalog_facets(db))


@router.get("/{track_id}", response_model=TrackOut)
def get_track(
    track_id: str,
    viewer: User | None = Depends(get_optional_user),
    db: OrmSession = Depends(get_db),
) -> TrackOut:
    row = access.visible(db, track_id, viewer)
    return track_out_with_state(db, row, viewer)
