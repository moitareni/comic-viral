import React, { useMemo } from "react";
import { AbsoluteFill, spring, useCurrentFrame, useVideoConfig } from "remotion";
import { CaptionItem, PresetType } from "../schema";

interface ViralCaptionsProps {
  captions: CaptionItem[];
  preset: PresetType;
  highlightWords?: string[];
  /** Optional scene-level highlight word lookup by ms */
  sceneHighlightsAtMs?: (ms: number) => string[];
}

function normalizeWord(w: string): string {
  return w
    .toLowerCase()
    .normalize("NFD")
    .replace(/[\u0300-\u036f]/g, "")
    .replace(/[^a-z0-9]/g, "");
}

/**
 * Single-word centered high-contrast viral captions:
 * - Mathematically centered horizontally on the 1080px canvas (x = 540).
 * - One word per screen, UPPERCASE.
 * - Normal words: vibrant YELLOW (#FFE800).
 * - Highlight words: vibrant RED (#FF2A2A).
 * - Thick rounded black outline rendered via SVG stroke (strokeLinejoin="round", paintOrder="stroke fill").
 */
export const ViralCaptions: React.FC<ViralCaptionsProps> = ({
  captions,
  preset,
  highlightWords = [],
  sceneHighlightsAtMs,
}) => {
  const frame = useCurrentFrame();
  const { fps } = useVideoConfig();
  const currentMs = (frame / fps) * 1000;

  const globalHighlightSet = useMemo(
    () => new Set(highlightWords.map((w) => normalizeWord(w))),
    [highlightWords]
  );

  if (captions.length === 0) return null;

  const activeIdx = captions.findIndex(
    (c) => currentMs >= c.startMs && currentMs < Math.max(c.startMs + 60, c.endMs)
  );
  if (activeIdx === -1) return null;

  const active = captions[activeIdx];
  // Display uppercase without trailing commas/periods cluttering the pop look (keep ? and !)
  const rawWord = active.text.trim().replace(/[.,;:]+$/g, "");
  const wordText = (rawWord || active.text.trim()).toUpperCase();
  if (!wordText) return null;

  const localHighlights = sceneHighlightsAtMs
    ? new Set(sceneHighlightsAtMs(currentMs).map((w) => normalizeWord(w)))
    : globalHighlightSet;

  const isHighlight = localHighlights.has(normalizeWord(wordText));
  const fillColor = isHighlight ? "#FF2A2A" : "#FFE800";

  const startFrame = Math.round((active.startMs / 1000) * fps);
  const pop = spring({
    frame: Math.max(0, frame - startFrame),
    fps,
    config: { damping: 14, stiffness: 300, mass: 0.55 },
  });

  // Dynamic font size so long words never overflow 1080px
  const len = wordText.length;
  const baseSize = len <= 6 ? 116 : len <= 9 ? 100 : len <= 12 ? 84 : 68;
  const centerY =
    preset === "kinetic-action" ? 960 : preset === "fullbleed-noir" ? 1180 : 1290;

  const scaleAnim = 0.84 + pop * 0.16;

  return (
    <AbsoluteFill
      style={{
        pointerEvents: "none",
        left: 0,
        top: centerY - 140,
        width: 1080,
        height: 280,
        display: "flex",
        justifyContent: "center",
        alignItems: "center",
      }}
    >
      <svg
        width="1080"
        height="280"
        viewBox="0 0 1080 280"
        style={{
          overflow: "visible",
          transform: `scale(${scaleAnim.toFixed(4)})`,
          transformOrigin: "540px 140px",
          filter: "drop-shadow(0px 10px 18px rgba(0, 0, 0, 0.72))",
        }}
      >
        <text
          x="540"
          y="150"
          textAnchor="middle"
          dominantBaseline="middle"
          fill={fillColor}
          stroke="#000000"
          strokeWidth={Math.round(baseSize * 0.28)}
          strokeLinejoin="round"
          strokeLinecap="round"
          style={{
            paintOrder: "stroke fill",
            fontFamily:
              "'Arial Rounded MT Bold', 'Nunito', 'Montserrat', 'Arial Black', 'Segoe UI Black', sans-serif",
            fontWeight: 900,
            fontSize: `${baseSize}px`,
            letterSpacing: "2px",
          }}
        >
          {wordText}
        </text>
      </svg>
    </AbsoluteFill>
  );
};
