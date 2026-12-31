"""Offline unit tests for portable workspace detection and anti-black-border camera clamping."""
from __future__ import annotations

import sys
from pathlib import Path

import pytest

SKILL_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(SKILL_ROOT / "scripts"))

from common.config import _detect_workspace_root, next_version_dir, sanitize_folder_name
from common.schemas import CameraIntent, PresetName, StoryboardScene
from smart_crop import compute_camera_for_scene

ALL_PRESETS: tuple[PresetName, ...] = ("blur-card", "fullbleed-noir", "kinetic-action")
ALL_INTENTS: tuple[CameraIntent, ...] = (
    "zoom_in",
    "zoom_out",
    "pan_left",
    "pan_right",
    "pan_up",
    "pan_down",
    "drift",
    "reveal_face",
)


def test_detect_workspace_root_agents_layout(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("COMIC_VIRAL_WORKSPACE_ROOT", raising=False)
    skill_dir = tmp_path / ".agents" / "skills" / "comic-viral"
    skill_dir.mkdir(parents=True)
    assert _detect_workspace_root(skill_dir) == tmp_path


def test_detect_workspace_root_claude_layout(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("COMIC_VIRAL_WORKSPACE_ROOT", raising=False)
    skill_dir = tmp_path / ".claude" / "skills" / "comic-viral"
    skill_dir.mkdir(parents=True)
    assert _detect_workspace_root(skill_dir) == tmp_path


def test_detect_workspace_root_markers(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("COMIC_VIRAL_WORKSPACE_ROOT", raising=False)
    (tmp_path / "comic-search").mkdir()
    (tmp_path / "audios").mkdir()
    skill_dir = tmp_path / "nested" / "custom" / "comic-viral"
    skill_dir.mkdir(parents=True)
    assert _detect_workspace_root(skill_dir) == tmp_path


def test_detect_workspace_root_env_override(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    override_dir = tmp_path / "custom_ws"
    override_dir.mkdir()
    monkeypatch.setenv("COMIC_VIRAL_WORKSPACE_ROOT", str(override_dir))
    assert _detect_workspace_root(SKILL_ROOT) == override_dir.resolve()


def test_sanitize_folder_name() -> None:
    assert sanitize_folder_name('Spider-Man: "Test" <1>?') == "Spider-Man Test 1"
    assert sanitize_folder_name("   ...") == "Untitled_Comic"


def test_next_version_dir_increments(tmp_path: Path) -> None:
    base = tmp_path / "Comic - 2026-12-30"
    v1 = next_version_dir(base)
    assert v1.name == "v1"
    v1.mkdir()
    v2 = next_version_dir(base)
    assert v2.name == "v2"
    v2.mkdir()
    assert next_version_dir(base).name == "v3"


@pytest.mark.parametrize("preset", ALL_PRESETS)
@pytest.mark.parametrize("intent", ALL_INTENTS)
@pytest.mark.parametrize(("img_w", "img_h"), [(900, 1600), (1600, 900)])
def test_camera_keyframes_clamp_and_motion(
    preset: PresetName,
    intent: CameraIntent,
    img_w: int,
    img_h: int,
) -> None:
    canvas_w, canvas_h = 1080, 1920
    scene = StoryboardScene(
        scene_id="s01",
        start_ms=0,
        end_ms=2500,
        media_path="panels/p01.jpg",
        fit_mode="auto",
        camera_intent=intent,
    )
    kf = compute_camera_for_scene(scene, preset, canvas_w, canvas_h, img_w, img_h)

    has_motion = (
        abs(kf.endScale - kf.startScale) >= 0.01
        or abs(kf.endX - kf.startX) >= 4.0
        or abs(kf.endY - kf.startY) >= 4.0
    )
    assert has_motion, f"Static frame detected for {preset}/{intent}/{img_w}x{img_h}: {kf}"

    ratio = img_w / float(img_h)
    is_full_bleed = preset != "blur-card" and ratio <= 1.05
    if is_full_bleed:
        max_sx = (canvas_w * (kf.startScale - 1.0)) / 2.0
        max_ex = (canvas_w * (kf.endScale - 1.0)) / 2.0
        max_sy = (canvas_h * (kf.startScale - 1.0)) / 2.0
        max_ey = (canvas_h * (kf.endScale - 1.0)) / 2.0
        assert abs(kf.startX) <= max_sx + 1e-6
        assert abs(kf.endX) <= max_ex + 1e-6
        assert abs(kf.startY) <= max_sy + 1e-6
        assert abs(kf.endY) <= max_ey + 1e-6
