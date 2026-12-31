import { z } from "zod";

export const PresetSchema = z.enum([
  "blur-card",
  "fullbleed-noir",
  "kinetic-action",
]);

export const TransitionSchema = z.enum([
  "cut",
  "zoom-punch",
  "blur-slide-left",
  "blur-slide-right",
  "blur-slide-up",
  "blur-slide-down",
  "whip-pan-left",
  "whip-pan-right",
  "whip-pan-up",
  "whip-pan-down",
  "zoom-blur-in",
  "zoom-blur-out",
  "spin-blur-cw",
  "spin-blur-ccw",
  "panel-pop-in",
  "glitch-cut",
  "flash-impact",
  "shake",
]);

export const CameraSchema = z.object({
  startScale: z.number().positive(),
  endScale: z.number().positive(),
  startX: z.number(),
  endX: z.number(),
  startY: z.number(),
  endY: z.number(),
});

export const ClipSubtitleCueSchema = z
  .object({
    start_ms: z.number().int().min(0),
    end_ms: z.number().int().positive(),
    text: z.string().min(1),
    speaker: z.string().nullable().optional(),
  })
  .refine((c) => c.end_ms > c.start_ms, {
    message: "Clip subtitle cue end_ms must be greater than start_ms",
  });

export const SceneSchema = z
  .object({
    scene_id: z.string().min(1),
    beat_id: z.string().default(""),
    start_ms: z.number().int().min(0),
    end_ms: z.number().int().positive(),
    media_type: z.enum(["panel", "video_clip"]).default("panel"),
    media_path: z.string().min(1),
    panel_id: z.string().nullable().optional(),
    fit_mode: z.enum(["auto", "full-bleed", "blur-card"]).default("auto"),
    aspect_ratio: z.number().positive().nullable().optional(),
    focal_point: z.tuple([z.number().min(0).max(1), z.number().min(0).max(1)]).default([0.5, 0.45]),
    camera_intent: z.string().default("zoom_in"),
    camera: CameraSchema.default({
      startScale: 1.0,
      endScale: 1.08,
      startX: 0,
      endX: 0,
      startY: 0,
      endY: 0,
    }),
    transition_in: TransitionSchema.default("cut"),
    transition_duration_frames: z.number().int().min(1).max(24).default(8),
    audio_mode: z.enum(["mute", "keep_with_ducking", "solo"]).default("mute"),
    clip_start_s: z.number().nullable().optional(),
    clip_end_s: z.number().nullable().optional(),
    clip_query: z.string().nullable().optional(),
    clip_phrase_hint: z.string().nullable().optional(),
    clip_subtitles: z.array(ClipSubtitleCueSchema).default([]),
    highlight_words: z.array(z.string()).default([]),
  })
  .refine((s) => s.end_ms > s.start_ms, {
    message: "Scene end_ms must be greater than start_ms",
  });

export const CaptionSchema = z.object({
  text: z.string(),
  startMs: z.number().min(0),
  endMs: z.number().min(0),
  timestampMs: z.number().nullable().default(null),
  confidence: z.number().nullable().default(1.0),
});

export const LikeReminderSchema = z.object({
  enabled: z.boolean().default(false),
  time_ms: z.number().int().min(0).nullable().optional(),
  duration_ms: z.number().int().min(800).max(8000).default(2400),
  text: z.string().default("HIT LIKE!"),
  scale: z.number().min(0.6).max(1.8).default(1.0),
  sfx_enabled: z.boolean().default(true),
  sfx_volume_db: z.number().default(-12.0),
});

export const ThumbnailSchema = z.object({
  headline: z.string().default(""),
  highlight_word: z.string().default(""),
  badge: z.string().nullable().optional(),
  scene_id: z.string().nullable().optional(),
});

export const StoryboardSchema = z.object({
  project_slug: z.string().default("default"),
  comic_title: z.string().default("Comic Short"),
  title: z.string().default("Comic Viral Short"),
  preset: PresetSchema.default("fullbleed-noir"),
  fps: z.number().int().min(24).max(60).default(30),
  width: z.number().int().positive().default(1080),
  height: z.number().int().positive().default(1920),
  duration_ms: z.number().int().positive(),
  master_audio_path: z.string().min(1),
  voiceover_path: z.string().nullable().optional(),
  show_safe_zones: z.boolean().default(false),
  overlays: z
    .object({
      vignette: z.boolean().default(false),
      grain: z.boolean().default(false),
      rain: z.boolean().default(false),
    })
    .default({ vignette: false, grain: false, rain: false }),
  like_reminder: LikeReminderSchema.default({
    enabled: false,
    duration_ms: 2400,
    text: "HIT LIKE!",
    scale: 1.0,
    sfx_enabled: true,
    sfx_volume_db: -12.0,
  }),
  thumbnail: ThumbnailSchema.nullable().optional(),
  music_tracks: z.array(z.any()).default([]),
  music_drops: z.array(z.any()).default([]),
  sfx_events: z.array(z.any()).default([]),
  scenes: z.array(SceneSchema).min(1),
  captions: z.array(CaptionSchema).default([]),
});

export type StoryboardProps = z.infer<typeof StoryboardSchema>;
export type StoryboardSceneProps = z.infer<typeof SceneSchema>;
export type CaptionItem = z.infer<typeof CaptionSchema>;
export type PresetType = z.infer<typeof PresetSchema>;
export type TransitionName = z.infer<typeof TransitionSchema>;
export type LikeReminderProps = z.infer<typeof LikeReminderSchema>;
export type ClipSubtitleCue = z.infer<typeof ClipSubtitleCueSchema>;
export type ThumbnailProps = z.infer<typeof ThumbnailSchema>;
