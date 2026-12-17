"""Progress events streamed to the CLI and the web app while an audit runs."""

from __future__ import annotations

import time
from dataclasses import asdict, dataclass, field
from typing import Literal

Kind = Literal["pack", "scout", "inventory", "fork_start", "fork_done", "refute", "verify", "snap", "finding", "done", "error"]


@dataclass
class Event:
    kind: Kind
    data: dict
    t: float = field(default_factory=time.time)

    def to_dict(self) -> dict:
        return asdict(self)
