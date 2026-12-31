"""Offline unit tests for perceptual loudness math and FFmpeg loudnorm JSON parsing."""
from __future__ import annotations

import sys
from pathlib import Path

SKILL_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(SKILL_ROOT / "scripts"))

from common.ffmpeg_utils import (
    compute_dark_tilt_db,
    compute_perceptual_gain_db,
    parse_loudnorm_json,
)


def test_perceptual_loud_bright_track() -> None:
    tilt = compute_dark_tilt_db(hpf_lufs=-9.46, raw_mid_rms=-15.51)
    gain = compute_perceptual_gain_db(hpf_lufs=-9.46, post_eq_mid_rms=-15.51)
    assert tilt == 0.0
    assert -6.5 <= gain <= -4.5


def test_perceptual_balanced_track() -> None:
    tilt = compute_dark_tilt_db(hpf_lufs=-12.27, raw_mid_rms=-17.00)
    gain = compute_perceptual_gain_db(hpf_lufs=-12.27, post_eq_mid_rms=-17.00)
    assert tilt == 0.0
    assert -4.5 <= gain <= -3.5


def test_perceptual_dark_track() -> None:
    tilt = compute_dark_tilt_db(hpf_lufs=-16.86, raw_mid_rms=-28.5)
    gain = compute_perceptual_gain_db(hpf_lufs=-16.86, post_eq_mid_rms=-30.72)
    assert tilt == -5.0
    assert 8.8 <= gain <= 9.8


def test_perceptual_clamps_extreme_outliers() -> None:
    assert compute_dark_tilt_db(hpf_lufs=-10.0, raw_mid_rms=-50.0) == -5.0
    assert compute_dark_tilt_db(hpf_lufs=-15.0, raw_mid_rms=-14.0) == 0.0
    assert compute_perceptual_gain_db(hpf_lufs=-40.0, post_eq_mid_rms=-60.0) == 12.0
    assert compute_perceptual_gain_db(hpf_lufs=0.0, post_eq_mid_rms=-2.0) == -14.0


def test_parse_loudnorm_json_valid() -> None:
    stderr = """
[Parsed_loudnorm_0 @ 0x0]
{
    "input_i" : "-16.77",
    "input_tp" : "-2.67",
    "input_lra" : "2.10",
    "input_thresh" : "-26.82",
    "output_i" : "-14.00",
    "output_tp" : "-1.00",
    "target_offset" : "0.12"
}
"""
    parsed = parse_loudnorm_json(stderr)
    assert parsed is not None
    assert parsed["input_i"] == "-16.77"
    assert parsed["output_i"] == "-14.00"


def test_parse_loudnorm_json_rejects_inf_and_garbage() -> None:
    inf_stderr = """
{
    "input_i" : "-inf",
    "input_tp" : "-inf",
    "input_lra" : "0.00",
    "input_thresh" : "-70.00"
}
"""
    assert parse_loudnorm_json(inf_stderr) is None
    assert parse_loudnorm_json("no json here at all") is None
    assert parse_loudnorm_json('{"input_i": broken}') is None
