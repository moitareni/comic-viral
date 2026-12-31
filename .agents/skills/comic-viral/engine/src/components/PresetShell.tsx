import React from "react";
import { AbsoluteFill, Audio, staticFile } from "remotion";
import { PresetType, StoryboardProps } from "../schema";
import { SceneSequenceRenderer } from "./SceneSequenceRenderer";
import { ViralCaptions } from "./ViralCaptions";
import { LikeReminderOverlay } from "./LikeReminderOverlay";
import { SafeZoneOverlay } from "./SafeZoneOverlay";

export type PresetShellProps = {
  props: StoryboardProps;
  mode: "blur-card" | "full-bleed";
  preset: PresetType;
  backgroundColor: string;
  overlays?: React.ReactNode;
};

export const PresetShell: React.FC<PresetShellProps> = ({
  props,
  mode,
  preset,
  backgroundColor,
  overlays,
}) => {
  const audioSrc = props.master_audio_path.startsWith("http")
    ? props.master_audio_path
    : staticFile(props.master_audio_path);

  const sceneHighlightsAtMs = (ms: number) => {
    const active = props.scenes.find((s) => ms >= s.start_ms && ms < s.end_ms);
    return active?.highlight_words ?? [];
  };

  return (
    <AbsoluteFill style={{ backgroundColor }}>
      <Audio src={audioSrc} />
      <SceneSequenceRenderer props={props} mode={mode} />
      {overlays}
      <ViralCaptions
        captions={props.captions}
        preset={preset}
        sceneHighlightsAtMs={sceneHighlightsAtMs}
      />
      <LikeReminderOverlay config={props.like_reminder} durationMs={props.duration_ms} />
      {props.show_safe_zones ? <SafeZoneOverlay /> : null}
    </AbsoluteFill>
  );
};
