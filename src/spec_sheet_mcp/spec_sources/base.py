from abc import ABC, abstractmethod

from .models import LoadedSpec


class SpecSource(ABC):
    """Abstract adapter for loading specs from external systems."""

    @abstractmethod
    def load(self) -> LoadedSpec:
        """Load and normalize a spec from the source."""
