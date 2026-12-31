import React from "react";
import { AbsoluteFill } from "remotion";
import { StoryboardProps } from "../schema";
import { PresetShell } from "../components/PresetShell";

export const KineticActionPreset: React.FC<StoryboardProps> = (props) => (
  <PresetShell
    props={props}
    mode="full-bleed"
    preset="kinetic-action"
    backgroundColor="#050507"
    overlays={
      <AbsoluteFill
        style={{
          pointerEvents: "none",
          background:
            "radial-gradient(ellipse at center, rgba(0,0,0,0.08) 0%, rgba(0,0,0,0.4) 100%)",
        }}
      />
    }
  />
);
