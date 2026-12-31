import React from "react";
import { AbsoluteFill, OffthreadVideo, staticFile, useVideoConfig } from "remotion";
import { StoryboardSceneProps } from "../schema";
import { CinemaClipSubtitles } from "./CinemaClipSubtitles";

interface VideoClipLayerProps {
  scene: StoryboardSceneProps;
}

export const VideoClipLayer: React.FC<VideoClipLayerProps> = ({ scene }) => {
  const { fps } = useVideoConfig();
  const src = scene.media_path.startsWith("http")
    ? scene.media_path
    : staticFile(scene.media_path);
  const startFrom = Math.max(0, Math.round((scene.clip_start_s ?? 0) * fps));
  const endAt =
    scene.clip_end_s != null && scene.clip_end_s > (scene.clip_start_s ?? 0)
      ? Math.round(scene.clip_end_s * fps)
      : undefined;

  return (
    <AbsoluteFill style={{ backgroundColor: "#000", overflow: "hidden" }}>
      <OffthreadVideo
        src={src}
        startFrom={startFrom}
        endAt={endAt}
        muted={true}
        style={{ width: "100%", height: "100%", objectFit: "cover" }}
      />
      <CinemaClipSubtitles subtitles={scene.clip_subtitles} />
    </AbsoluteFill>
  );
};
