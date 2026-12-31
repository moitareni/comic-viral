import React from "react";
import { AbsoluteFill, useCurrentFrame } from "remotion";
import { StoryboardProps } from "../schema";
import { PresetShell } from "../components/PresetShell";

const RainOverlay: React.FC = () => {
  const frame = useCurrentFrame();
  const drops = Array.from({ length: 24 }, (_, i) => {
    const x = (i * 47 + 17) % 1080;
    const speed = 36 + (i % 5) * 9;
    const y = ((frame * speed + i * 173) % 2120) - 200;
    const h = 44 + (i % 4) * 18;
    return { x, y, h, key: i };
  });
  return (
    <AbsoluteFill style={{ pointerEvents: "none", opacity: 0.2 }}>
      <svg width="1080" height="1920" viewBox="0 0 1080 1920">
        {drops.map((d) => (
          <line
            key={d.key}
            x1={d.x}
            y1={d.y}
            x2={d.x - 10}
            y2={d.y + d.h}
            stroke="#cfe8ff"
            strokeWidth="2"
            strokeLinecap="round"
          />
        ))}
      </svg>
    </AbsoluteFill>
  );
};

export const FullbleedNoirPreset: React.FC<StoryboardProps> = (props) => (
  <PresetShell
    props={props}
    mode="full-bleed"
    preset="fullbleed-noir"
    backgroundColor="#040406"
    overlays={
      <>
        {props.overlays?.rain ? <RainOverlay /> : null}
        {props.overlays?.vignette !== false ? (
          <AbsoluteFill
            style={{
              pointerEvents: "none",
              background:
                "radial-gradient(ellipse at center, rgba(0,0,0,0) 44%, rgba(0,0,0,0.62) 100%)",
            }}
          />
        ) : null}
        {props.overlays?.grain ? (
          <AbsoluteFill
            style={{
              pointerEvents: "none",
              opacity: 0.05,
              backgroundImage:
                "repeating-radial-gradient(circle at 17% 32%, #fff 0, #000 1px, transparent 2px)",
            }}
          />
        ) : null}
      </>
    }
  />
);
