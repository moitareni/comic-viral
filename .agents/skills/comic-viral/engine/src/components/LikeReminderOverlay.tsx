import React from "react";
import { AbsoluteFill, interpolate, spring, useCurrentFrame, useVideoConfig } from "remotion";
import { LikeReminderProps } from "../schema";

const SPARK_ANGLES = [0, 45, 90, 135, 180, 225, 270, 315];

export const LikeReminderOverlay: React.FC<{
  config?: LikeReminderProps;
  durationMs: number;
}> = ({ config, durationMs }) => {
  const frame = useCurrentFrame();
  const { fps } = useVideoConfig();

  if (!config?.enabled) {
    return null;
  }

  const startMs = config.time_ms != null ? config.time_ms : Math.round(durationMs * 0.45);
  const startFrame = Math.round((startMs / 1000) * fps);
  const durFrames = Math.max(24, Math.round(((config.duration_ms || 2400) / 1000) * fps));
  const localFrame = frame - startFrame;

  if (localFrame < 0 || localFrame >= durFrames) {
    return null;
  }

  const exitFrames = 12;
  const clickFrame = Math.round(0.42 * fps);

  // Entry spring
  const enter = spring({
    frame: localFrame,
    fps,
    config: { damping: 13, stiffness: 190, mass: 0.7 },
  });

  // Exit ease
  const exitProgress =
    localFrame > durFrames - exitFrames
      ? interpolate(localFrame, [durFrames - exitFrames, durFrames], [0, 1], {
          extrapolateLeft: "clamp",
          extrapolateRight: "clamp",
        })
      : 0;

  // Click bounce on thumbs-up icon
  const clicked = localFrame >= clickFrame;
  const clickSpring = clicked
    ? spring({
        frame: localFrame - clickFrame,
        fps,
        config: { damping: 9, stiffness: 260, mass: 0.6 },
      })
    : 0;

  const iconScale = clicked
    ? interpolate(clickSpring, [0, 0.45, 1], [1.0, 1.48, 1.12])
    : 1.0;
  const iconTilt = clicked
    ? interpolate(clickSpring, [0, 0.4, 1], [0, -18, 0])
    : 0;

  // Radial sparks right after click
  const sparkT = clicked
    ? interpolate(localFrame - clickFrame, [0, 16], [0, 1], {
        extrapolateLeft: "clamp",
        extrapolateRight: "clamp",
      })
    : 0;
  const sparkOpacity = clicked
    ? interpolate(localFrame - clickFrame, [0, 4, 16], [0, 1, 0], {
        extrapolateLeft: "clamp",
        extrapolateRight: "clamp",
      })
    : 0;

  const userScale = config.scale ?? 1.0;
  const pillClickPulse = clicked
    ? interpolate(clickSpring, [0, 0.35, 1], [1.0, 1.09, 1.0])
    : 1.0;
  const pillOpacity = interpolate(enter, [0, 0.5], [0, 1], { extrapolateRight: "clamp" }) * (1 - exitProgress);
  const pillScale =
    interpolate(enter, [0, 1], [0.58, 1.0]) *
    interpolate(exitProgress, [0, 1], [1.0, 0.85]) *
    pillClickPulse *
    userScale;
  const pillY = interpolate(enter, [0, 1], [-48, 0]) + interpolate(exitProgress, [0, 1], [0, -38]);

  const accentColor = clicked ? "#FFE800" : "#FFFFFF";
  const borderColor = clicked ? "#FFE800" : "rgba(255, 255, 255, 0.35)";
  const glowShadow = clicked
    ? "0 18px 48px rgba(0,0,0,0.68), 0 0 42px rgba(255,232,0,0.58)"
    : "0 14px 36px rgba(0,0,0,0.58)";
  const labelText = config.text || "HIT LIKE!";

  return (
    <AbsoluteFill
      style={{
        pointerEvents: "none",
        justifyContent: "flex-start",
        alignItems: "center",
        paddingTop: 256,
      }}
    >
      <div
        style={{
          opacity: pillOpacity,
          transform: `translateY(${pillY}px) scale(${pillScale})`,
          display: "flex",
          alignItems: "center",
          gap: 24,
          padding: "22px 48px 22px 30px",
          borderRadius: 999,
          background: "rgba(10, 14, 24, 0.93)",
          border: `5px solid ${borderColor}`,
          boxShadow: glowShadow,
        }}
      >
        <div
          style={{
            position: "relative",
            width: 86,
            height: 86,
            display: "flex",
            alignItems: "center",
            justifyContent: "center",
            borderRadius: "50%",
            background: clicked ? "#FF2A2A" : "rgba(255,255,255,0.14)",
          }}
        >
          {/* Radial burst sparks */}
          {clicked && sparkOpacity > 0 ? (
            <svg
              width="190"
              height="190"
              viewBox="-95 -95 190 190"
              style={{ position: "absolute", overflow: "visible", pointerEvents: "none" }}
            >
              {SPARK_ANGLES.map((deg) => {
                const rad = (deg * Math.PI) / 180;
                const r1 = 40 + sparkT * 30;
                const r2 = 54 + sparkT * 42;
                return (
                  <line
                    key={deg}
                    x1={Math.cos(rad) * r1}
                    y1={Math.sin(rad) * r1}
                    x2={Math.cos(rad) * r2}
                    y2={Math.sin(rad) * r2}
                    stroke="#FFE800"
                    strokeWidth="6.5"
                    strokeLinecap="round"
                    opacity={sparkOpacity}
                  />
                );
              })}
            </svg>
          ) : null}

          <svg
            width="52"
            height="52"
            viewBox="0 0 24 24"
            fill={accentColor}
            style={{
              transform: `scale(${iconScale}) rotate(${iconTilt}deg)`,
              filter: "drop-shadow(0 3px 6px rgba(0,0,0,0.5))",
            }}
          >
            <path d="M2 21h4V9H2v12zM22 10.5c0-.83-.67-1.5-1.5-1.5h-6.31l.95-4.57.03-.32c0-.41-.17-.79-.44-1.06L13.67 2 7.59 8.08C7.22 8.45 7 8.95 7 9.5v9.5C7 20.1 7.9 21 9 21h9c.83 0 1.54-.5 1.84-1.22l3.02-7.05c.09-.23.14-.47.14-.73v-1.5z" />
          </svg>
        </div>

        <span
          style={{
            color: clicked ? "#FFE800" : "#FFFFFF",
            fontFamily: '"Impact", "Arial Black", "Segoe UI", sans-serif',
            fontSize: labelText.length > 13 ? 52 : 56,
            fontWeight: 900,
            letterSpacing: "0.04em",
            textTransform: "uppercase",
            textShadow: "0 4px 0 rgba(0,0,0,0.9)",
          }}
        >
          {labelText}
        </span>
      </div>
    </AbsoluteFill>
  );
};
