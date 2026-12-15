"""Generator base class adapted from OptMATH to CP-SAT.

OptMATH's base class type-hints the return value as ``gurobipy.Model``. This
adaptation uses ``cp_model.CpModel`` while keeping the same
``Generator(parameters, seed)`` / ``generate_instance()`` convention.
"""

from __future__ import annotations

from abc import ABC, abstractmethod
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from ortools.sat.python import cp_model


class BaseGenerator(ABC):
    """Abstract base class for optimization-problem instance generators."""

    @abstractmethod
    def generate_instance(self) -> "cp_model.CpModel":
        """Generate an instance and return its CP-SAT model."""
        raise NotImplementedError
