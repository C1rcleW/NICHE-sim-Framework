"""Micro-intervention schema, registry, and audit records.

Phase 1 is deliberately model-neutral: an intervention is an explicit,
scheduled object applied at a fixed step boundary by a registered handler.
With no interventions, :class:`~family_abm.core.simulation.Simulation` keeps
its original dynamics and random stream.
"""
from __future__ import annotations

import math
from collections.abc import Callable, Mapping
from dataclasses import dataclass, field
from types import MappingProxyType
from typing import Any

InterventionHandler = Callable[["Intervention", Any, int], Mapping[str, Any] | None]


@dataclass(frozen=True)
class Intervention:
    """A scheduled micro-intervention.

    ``start_step`` and ``end_step`` are inclusive; ``None`` for ``end_step``
    means the intervention remains active indefinitely. ``target`` is an
    optional agent id (family or member); handlers may also use ``params``.
    """

    id: str
    kind: str
    start_step: int = 0
    end_step: int | None = None
    target: str | None = None
    dose: float = 1.0
    params: Mapping[str, Any] = field(default_factory=dict)

    def __post_init__(self) -> None:
        if not isinstance(self.id, str) or not self.id.strip():
            raise ValueError("intervention id 必须是非空字符串")
        if not isinstance(self.kind, str) or not self.kind.strip():
            raise ValueError("intervention kind 必须是非空字符串")
        if isinstance(self.start_step, bool) or not isinstance(self.start_step, int):
            raise ValueError(f"start_step 必须是整数，收到 {self.start_step!r}")
        if self.start_step < 0:
            raise ValueError(f"start_step 必须 >= 0，收到 {self.start_step}")
        if self.end_step is not None:
            if isinstance(self.end_step, bool) or not isinstance(self.end_step, int):
                raise ValueError(f"end_step 必须是整数或 None，收到 {self.end_step!r}")
            if self.end_step < self.start_step:
                raise ValueError(
                    f"end_step ({self.end_step}) 不能早于 start_step ({self.start_step})"
                )
        dose = float(self.dose)
        if not math.isfinite(dose):
            raise ValueError(f"dose 必须是有限数值，收到 {self.dose!r}")
        object.__setattr__(self, "id", self.id.strip())
        object.__setattr__(self, "kind", self.kind.strip())
        object.__setattr__(self, "dose", dose)
        object.__setattr__(self, "params", MappingProxyType(dict(self.params)))

    def is_active(self, step: int) -> bool:
        return step >= self.start_step and (
            self.end_step is None or step <= self.end_step
        )

    def to_dict(self) -> dict[str, Any]:
        return {
            "id": self.id,
            "kind": self.kind,
            "start_step": self.start_step,
            "end_step": self.end_step,
            "target": self.target,
            "dose": self.dose,
            "params": dict(self.params),
        }


@dataclass(frozen=True)
class InterventionAudit:
    """One application attempt of an intervention, suitable for the recorder."""

    step: int
    intervention_id: str
    kind: str
    target: str | None
    dose: float
    params: dict[str, Any]
    status: str
    result: dict[str, Any] | None = None
    error: str | None = None

    def to_dict(self) -> dict[str, Any]:
        return {
            "step": self.step,
            "intervention_id": self.intervention_id,
            "kind": self.kind,
            "target": self.target,
            "dose": self.dose,
            "params": dict(self.params),
            "status": self.status,
            "result": dict(self.result) if self.result is not None else None,
            "error": self.error,
        }


class InterventionRegistry:
    """Map intervention ``kind`` names to model-specific handlers."""

    def __init__(self) -> None:
        self._handlers: dict[str, InterventionHandler] = {}

    def register(self, kind: str, handler: InterventionHandler) -> None:
        name = str(kind).strip()
        if not name:
            raise ValueError("干预 kind 不能为空")
        if not callable(handler):
            raise TypeError("干预 handler 必须可调用")
        self._handlers[name] = handler

    def unregister(self, kind: str) -> None:
        self._handlers.pop(str(kind).strip(), None)

    def kinds(self) -> list[str]:
        return sorted(self._handlers)

    def apply(self, intervention: Intervention, environment: Any, step: int) -> dict[str, Any] | None:
        handler = self._handlers.get(intervention.kind)
        if handler is None:
            raise ValueError(
                f"未注册的干预 kind={intervention.kind!r}；已注册：{self.kinds()}"
            )
        result = handler(intervention, environment, step)
        if result is None:
            return None
        if not isinstance(result, Mapping):
            raise TypeError(
                f"干预 handler 返回值必须是 Mapping 或 None，收到 {type(result).__name__}"
            )
        return dict(result)
