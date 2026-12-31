import React, { useState } from "react";
import { AbsoluteFill, Img, interpolate, staticFile, useCurrentFrame } from "remotion";
import { StoryboardSceneProps } from "../schema";

interface CameraPanelProps {
  scene: StoryboardSceneProps;
  durationInFrames: number;
  mode: "blur-card" | "full-bleed";
}

/**
 * Guarantees ZERO black borders on every frame:
 * 1) ALWAYS renders a full-bleed 1080x1920 zoomed Gaussian-blurred replica backdrop.
 * 2) Wide/horizontal panels (aspect_ratio > 1.05) or blur-card mode frame sharply as a centered card over the blurred replica.
 * 3) Full-bleed vertical panels anchor via objectPosition(focal_point) and clamp pan strictly inside scale slack.
 */
export const CameraPanel: React.FC<CameraPanelProps> = ({ scene, durationInFrames, mode }) => {
  const frame = useCurrentFrame();
  const [detectedRatio, setDetectedRatio] = useState<number | null>(scene.aspect_ratio ?? null);

  const safeDur = Math.max(1, durationInFrames - 1);
  const { startScale, endScale, startX, endX, startY, endY } = scene.camera;

  const scale = interpolate(frame, [0, safeDur], [startScale, endScale], {
    extrapolateLeft: "clamp",
    extrapolateRight: "clamp",
  });
  const rawTx = interpolate(frame, [0, safeDur], [startX, endX], {
    extrapolateLeft: "clamp",
    extrapolateRight: "clamp",
  });
  const rawTy = interpolate(frame, [0, safeDur], [startY, endY], {
    extrapolateLeft: "clamp",
    extrapolateRight: "clamp",
  });

  const src = scene.media_path.startsWith("http")
    ? scene.media_path
    : staticFile(scene.media_path);

  const effectiveRatio = scene.aspect_ratio ?? detectedRatio ?? 0.72;
  const useCard =
    mode === "blur-card" ||
    scene.fit_mode === "blur-card" ||
    (scene.fit_mode === "auto" && effectiveRatio > 1.05);

  const onImgLoad = (e: React.SyntheticEvent<HTMLImageElement>) => {
    const img = e.currentTarget;
    if (img.naturalWidth > 0 && img.naturalHeight > 0 && detectedRatio === null) {
      setDetectedRatio(img.naturalWidth / img.naturalHeight);
    }
  };

  // Clamp translation strictly within the slack of the 1080x1920 box so edges never leak
  const fullScale = Math.max(1.02, scale);
  const maxTx = Math.max(0, (1080 * (fullScale - 1)) / 2 - 2);
  const maxTy = Math.max(0, (1920 * (fullScale - 1)) / 2 - 2);
  const tx = Math.max(-maxTx, Math.min(maxTx, rawTx));
  const ty = Math.max(-maxTy, Math.min(maxTy, rawTy));

  const fx = Math.round((scene.focal_point?.[0] ?? 0.5) * 100);
  const fy = Math.round((scene.focal_point?.[1] ?? 0.45) * 100);

  return (
    <AbsoluteFill style={{ backgroundColor: "#0a0a0d", overflow: "hidden" }}>
      {/* Layer 1: ALWAYS replicated, amplified, blurred backdrop (never black!) */}
      <AbsoluteFill
        style={{
          transform: `scale(${(1.28 + (scale - 1) * 0.18).toFixed(4)})`,
          filter: "blur(34px) brightness(0.46) saturate(1.18)",
        }}
      >
        <Img
          src={src}
          onLoad={onImgLoad}
          style={{ width: "100%", height: "100%", objectFit: "cover", objectPosition: `${fx}% ${fy}%` }}
        />
      </AbsoluteFill>

      {useCard ? (
        /* Layer 2A: Sharp centered comic panel card over blurred replica */
        <AbsoluteFill
          style={{
            display: "flex",
            justifyContent: "center",
            alignItems: "center",
            padding: "210px 44px 360px 44px",
          }}
        >
          <div
            style={{
              width: "100%",
              height: "100%",
              display: "flex",
              justifyContent: "center",
              alignItems: "center",
              transform: `translate3d(${(rawTx * 0.25).toFixed(2)}px, ${(rawTy * 0.25).toFixed(2)}px, 0) scale(${Math.min(1.12, Math.max(0.98, scale)).toFixed(4)})`,
            }}
          >
            <Img
              src={src}
              onLoad={onImgLoad}
              style={{
                maxWidth: "100%",
                maxHeight: "100%",
                objectFit: "contain",
                borderRadius: 14,
                boxShadow: "0 24px 68px rgba(0, 0, 0, 0.78)",
                border: "3px solid rgba(255, 255, 255, 0.18)",
              }}
            />
          </div>
        </AbsoluteFill>
      ) : (
        /* Layer 2B: Full-bleed edge-to-edge panel with strictly clamped motion */
        <AbsoluteFill
          style={{
            transform: `translate3d(${tx.toFixed(2)}px, ${ty.toFixed(2)}px, 0) scale(${fullScale.toFixed(4)})`,
            transformOrigin: "center center",
          }}
        >
          <Img
            src={src}
            onLoad={onImgLoad}
            style={{
              width: "100%",
              height: "100%",
              objectFit: "cover",
              objectPosition: `${fx}% ${fy}%`,
            }}
          />
        </AbsoluteFill>
      )}
    </AbsoluteFill>
  );
};
