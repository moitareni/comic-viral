import React from "react";
import { Composition } from "remotion";
import { StoryboardProps, StoryboardSchema } from "./schema";
import { BlurCardPreset } from "./presets/BlurCard";
import { FullbleedNoirPreset } from "./presets/FullbleedNoir";
import { KineticActionPreset } from "./presets/KineticAction";

const ComicShortRouter: React.FC<StoryboardProps> = (props) => {
  switch (props.preset) {
    case "blur-card":
      return <BlurCardPreset {...props} />;
    case "fullbleed-noir":
      return <FullbleedNoirPreset {...props} />;
    case "kinetic-action":
    default:
      return <KineticActionPreset {...props} />;
  }
};

const defaultProps: StoryboardProps = {
  project_slug: "preview",
  comic_title: "Comic Preview",
  title: "Comic Short Preview",
  preset: "kinetic-action",
  fps: 30,
  width: 1080,
  height: 1920,
  duration_ms: 5000,
  master_audio_path: "06_master_audio.wav",
  show_safe_zones: false,
  overlays: { vignette: true, grain: false, rain: false },
  like_reminder: {
    enabled: false,
    duration_ms: 2400,
    text: "HIT LIKE!",
    scale: 1.0,
    sfx_enabled: true,
    sfx_volume_db: -12.0,
  },
  thumbnail: null,
  music_tracks: [],
  music_drops: [],
  sfx_events: [],
  scenes: [
    {
      scene_id: "s01",
      beat_id: "b01",
      start_ms: 0,
      end_ms: 5000,
      media_type: "panel",
      media_path: "panels/placeholder.jpg",
      fit_mode: "auto",
      focal_point: [0.5, 0.45],
      camera_intent: "zoom_in",
      camera: { startScale: 1.0, endScale: 1.12, startX: 0, endX: 0, startY: 0, endY: 0 },
      transition_in: "cut",
      transition_duration_frames: 6,
      audio_mode: "mute",
      clip_subtitles: [],
      highlight_words: [],
    },
  ],
  captions: [],
};

export const RemotionRoot: React.FC = () => {
  return (
    <Composition
      id="ComicShort"
      component={ComicShortRouter}
      schema={StoryboardSchema}
      durationInFrames={150}
      fps={30}
      width={1080}
      height={1920}
      defaultProps={defaultProps}
      calculateMetadata={({ props }) => {
        const fps = props.fps || 30;
        const durationInFrames = Math.max(1, Math.round((props.duration_ms / 1000) * fps));
        return {
          fps,
          durationInFrames,
          width: props.width || 1080,
          height: props.height || 1920,
        };
      }}
    />
  );
};
