from dataclasses import dataclass, field
from typing import Optional


@dataclass
class Repo:
    id: int
    name: str
    full_name: str
    url: str
    stars: int
    description: Optional[str] = None
    language: Optional[str] = None
    topics: list[str] = field(default_factory=list)
    category: Optional[str] = None
    notes: Optional[str] = None

    @property
    def language_display(self) -> str:
        return self.language or "N/A"


@dataclass
class Category:
    name: str
    description: str
    repos: list[str] = field(default_factory=list)
