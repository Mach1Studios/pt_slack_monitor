from __future__ import annotations

import dataclasses
import pathlib
from typing import Optional


@dataclasses.dataclass(frozen=True)
class SessionInfo:
    name: str
    path: Optional[pathlib.Path]

    def lock_path(self) -> Optional[pathlib.Path]:
        if not self.path:
            return None
        return self.path.with_suffix(self.path.suffix + ".lock.json")


@dataclasses.dataclass(frozen=True)
class SessionState:
    info: SessionInfo
    opened_at: float

    @property
    def name(self) -> str:
        return self.info.name

    @property
    def path(self) -> Optional[pathlib.Path]:
        return self.info.path

    @property
    def lock_path(self) -> Optional[pathlib.Path]:
        return self.info.lock_path()
