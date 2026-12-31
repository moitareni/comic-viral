import React from "react";
import { StoryboardProps } from "../schema";
import { PresetShell } from "../components/PresetShell";

export const BlurCardPreset: React.FC<StoryboardProps> = (props) => (
  <PresetShell
    props={props}
    mode="blur-card"
    preset="blur-card"
    backgroundColor="#0a0a0d"
  />
);
