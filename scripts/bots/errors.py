"""Errors that decide how one turn of the swarm ends.

`Failure` means the hub did something it must not do (or the probe itself is
broken); `StartupError` means the swarm cannot even begin.
"""

from __future__ import annotations


class Failure(Exception):
    """A probe observed something the hub must not do."""


class StartupError(Exception):
    """The swarm cannot start (hub unreachable, accounts not provisioned)."""
