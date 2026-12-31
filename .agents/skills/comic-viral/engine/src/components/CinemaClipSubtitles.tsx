import React from "react";
import { interpolate, useCurrentFrame, useVideoConfig } from "remotion";
import { ClipSubtitleCue } from "../schema";

/**
 * Sober streaming/cinema-style subtitles for audible movie clip scenes.
 * Intentionally distinct from ViralCaptions (no bounce, sentence case, soft dark bar).
 */
export const CinemaClipSubtitles: React.FC<{
  subtitles?: ClipSubtitleCue[];
}> = ({ subtitles = [] }) => {
  const frame = useCurrentFrame();
  const { fps } = useVideoConfig();

  if (!subtitles || subtitles.length === 0) {
    return null;
  }

  const localMs = (frame / fps) * 1000;
  const active = subtitles.find((c) => localMs >= c.start_ms && localMs < c.end_ms);
  if (!active) {
    return null;
  }

  const cueStartFrame = (active.start_ms / 1000) * fps;
  const cueEndFrame = (active.end_ms / 1000) * fps;
  const fadeIn = interpolate(frame, [cueStartFrame, cueStartFrame + 4], [0, 1], {
    extrapolateLeft: "clamp",
    extrapolateRight: "clamp",
  });
  const fadeOut = interpolate(frame, [cueEndFrame - 4, cueEndFrame], [1, 0], {
    extrapolateLeft: "clamp",
    extrapolateRight: "clamp",
  });
  const opacity = Math.min(fadeIn, fadeOut);
  const text = active.text.trim();
  if (!text) {
    return null;
  }

  return (
    <div
      style={{
        position: "absolute",
        bottom: 430,
        left: 0,
        width: 1080,
        padding: "0 96px",
        boxSizing: "border-box",
        display: "flex",
        justifyContent: "center",
        pointerEvents: "none",
      }}
    >
      <div
        style={{
          opacity,
          maxWidth: 888,
          background: "rgba(8, 10, 14, 0.74)",
          borderRadius: 10,
          padding: "14px 28px",
          border: "1px solid rgba(255, 255, 255, 0.14)",
          boxShadow: "0 8px 24px rgba(0, 0, 0, 0.55)",
        }}
      >
        <div
          style={{
            color: "#F4F4F6",
            fontFamily: "'Segoe UI', 'Inter', 'Helvetica Neue', Arial, sans-serif",
            fontWeight: 600,
            fontSize: text.length > 56 ? 34 : 38,
            lineHeight: 1.32,
            letterSpacing: "0.01em",
            textAlign: "center",
            textShadow: "0 2px 6px rgba(0, 0, 0, 0.9)",
          }}
        >
          {text}
        </div>
      </div>
    </div>
  );
};
