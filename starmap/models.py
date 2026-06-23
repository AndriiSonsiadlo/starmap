from dataclasses import dataclass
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
    topics: list = None
    category: Optional[str] = None


@dataclass
class Category:
    name: str
    description: str
    repos: list = None
