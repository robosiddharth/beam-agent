"""
Beam Set-of-Marks (SoM) Grounding Engine
Provides discrete numerical marks over visual UI clusters, eliminating floating-point
coordinate hallucination during computer-use interactions.
"""

from typing import Dict, List, Optional, Tuple
from pydantic import BaseModel, Field


class MarkElement(BaseModel):
    mark_id: int
    label: str
    bounding_box: tuple[int, int, int, int]  # (x, y, width, height)
    center_point: tuple[int, int]
    role: Optional[str] = "button"


class SetOfMarksRegistry:
    """Manages active interactive marks for the current screen."""

    def __init__(self):
        self.active_marks: dict[int, MarkElement] = {}

    def register_marks(self, elements: list[dict]) -> list[MarkElement]:
        """Registers detected interactive elements and assigns sequential mark IDs."""
        self.active_marks.clear()
        results = []
        for i, el in enumerate(elements, start=1):
            bbox = el.get("bbox", (0, 0, 10, 10))
            center = (bbox[0] + bbox[2] // 2, bbox[1] + bbox[3] // 2)
            mark = MarkElement(
                mark_id=i,
                label=el.get("label", f"element_{i}"),
                bounding_box=bbox,
                center_point=center,
                role=el.get("role", "button"),
            )
            self.active_marks[i] = mark
            results.append(mark)
        return results

    def get_mark_target(self, mark_id: int) -> Optional[tuple[int, int]]:
        """Resolves a mark ID into exact click coordinates (center point)."""
        mark = self.active_marks.get(mark_id)
        return mark.center_point if mark else None

    def format_marks_for_prompt(self) -> str:
        """Formats active marks into a structured prompt guide."""
        if not self.active_marks:
            return "No interactive elements marked."

        lines = ["[Set-of-Marks Available Elements]"]
        for mark_id, el in sorted(self.active_marks.items()):
            lines.append(f"[{mark_id}] {el.role}: '{el.label}' at center {el.center_point}")
        return "\n".join(lines)
