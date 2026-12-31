import React from "react";
import { AbsoluteFill } from "remotion";

/**
 * Safe zone visual guide for TikTok, Instagram Reels, and YouTube Shorts (1080x1920):
 * top >= 220px, bottom <= 1520px, left >= 60px, right <= 900px.
 */
export const SafeZoneOverlay: React.FC = () => {
  return (
    <AbsoluteFill style={{ pointerEvents: "none", zIndex: 999 }}>
      {/* Shaded unsafe bands */}
      <div style={{ position: "absolute", top: 0, left: 0, right: 0, height: 220, background: "rgba(255,0,0,0.18)" }} />
      <div style={{ position: "absolute", bottom: 0, left: 0, right: 0, height: 400, background: "rgba(255,0,0,0.18)" }} />
      <div style={{ position: "absolute", top: 220, bottom: 400, left: 0, width: 60, background: "rgba(255,0,0,0.14)" }} />
      <div style={{ position: "absolute", top: 220, bottom: 400, right: 0, width: 180, background: "rgba(255,0,0,0.18)" }} />
      {/* Green safe frame */}
      <div
        style={{
          position: "absolute",
          top: 220,
          left: 60,
          width: 840,
          height: 1300,
          border: "3px dashed rgba(0,255,140,0.9)",
          boxSizing: "border-box",
        }}
      >
        <div
          style={{
            position: "absolute",
            top: 8,
            left: 10,
            color: "rgba(0,255,140,0.95)",
            fontFamily: "monospace",
            fontSize: 20,
            fontWeight: 700,
            textShadow: "0 2px 4px #000",
          }}
        >
          SAFE ZONE 60..900 x 220..1520
        </div>
      </div>
    </AbsoluteFill>
  );
};
