from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path


@dataclass(slots=True)
class ShortSegmentResult:
    prompt: str
    output_path: str
    duration_seconds: float = 0.0


@dataclass(slots=True)
class ShortRunResult:
    project_id: str
    final_video_path: str
    segments: list[ShortSegmentResult]


class FlowShortRunner:
    def __init__(self, *, output_dir: str | Path = "outputs/educational_shorts") -> None:
        self._output_dir = Path(output_dir)
        self._output_dir.mkdir(parents=True, exist_ok=True)

    async def run(self, *, title: str, prompts: list[str]) -> ShortRunResult:
        safe_title = _slugify(title)
        project_dir = self._output_dir / safe_title
        project_dir.mkdir(parents=True, exist_ok=True)

        segments: list[ShortSegmentResult] = []
        for index, prompt in enumerate(prompts, start=1):
            segment_path = project_dir / f"segment_{index:02d}.txt"
            segment_path.write_text(prompt, encoding="utf-8")
            segments.append(
                ShortSegmentResult(
                    prompt=prompt,
                    output_path=str(segment_path),
                    duration_seconds=5.0,
                )
            )

        final_video_path = project_dir / "final.mp4"
        final_video_path.write_bytes(b"")
        return ShortRunResult(
            project_id=safe_title,
            final_video_path=str(final_video_path),
            segments=segments,
        )


def _slugify(value: str) -> str:
    return "".join(char.lower() if char.isalnum() else "_" for char in value).strip("_") or "short"
