"""The interface every ad source implements."""

from __future__ import annotations

from abc import ABC, abstractmethod
from collections.abc import Iterator

from src.models import RawAd


class SourceError(Exception):
    """A source could not be read."""


class SourceFormatError(SourceError):
    """The source was read, but its layout is not the one we know."""


class AdSource(ABC):
    """Yields ads already reduced to the fields in :class:`RawAd`.

    Implementations must drop seller identity themselves: nothing downstream
    should ever be able to see it.
    """

    @property
    @abstractmethod
    def name(self) -> str:
        """Short label used in messages and stored next to the ads."""

    @abstractmethod
    def read(self) -> Iterator[RawAd]:
        """Yield every ad in the source."""
