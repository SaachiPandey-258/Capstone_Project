"""List usable Iyer 2023 voice recordings for local demos.

These recordings are training/dataset samples, not independent test data and
not evidence of clinical accuracy.
"""

from __future__ import annotations

import os
from pathlib import Path

from backend.audio_features import AudioExtractionError, extract_audio_features

BASE_DIR = Path(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
IYER_DIR = BASE_DIR / "data" / "iyer2023"
OUTPUT = BASE_DIR / "docs" / "demo_samples.md"


def list_demo_samples(root: Path = IYER_DIR) -> list[dict[str, object]]:
    samples: list[dict[str, object]] = []
    for label, folder in (("PD", "PD_AH"), ("healthy", "HC_AH")):
        for path in sorted((root / folder).glob("*.wav")):
            data = path.read_bytes()
            try:
                extraction = extract_audio_features(data, ".wav")
            except (AudioExtractionError, Exception):
                continue
            duration = float(extraction.quality.get("duration_seconds", 0))
            if duration >= 3:
                samples.append({
                    "label": label,
                    "path": path.relative_to(BASE_DIR).as_posix(),
                    "duration": duration,
                })
    return samples


def main() -> None:
    samples = list_demo_samples()
    lines = [
        "# Demo voice samples",
        "",
        "These are Iyer 2023 training recordings, not a test of accuracy.",
        "They are included only as local demo inputs that pass the app's 3-second",
        "voice quality extraction checks.",
        "",
        "| Status | Duration (s) | Recording |",
        "|---|---:|---|",
    ]
    for sample in samples:
        lines.append(
            f"| {sample['label']} | {float(sample['duration']):.2f} | "
            f"`{sample['path']}` |"
        )
    OUTPUT.parent.mkdir(parents=True, exist_ok=True)
    OUTPUT.write_text("\n".join(lines) + "\n", encoding="utf-8")
    print(f"Wrote {len(samples)} usable samples to {OUTPUT}")


if __name__ == "__main__":
    main()
