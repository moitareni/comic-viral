import React from "react";
import { AbsoluteFill, Easing, interpolate, useCurrentFrame } from "remotion";
import { TransitionPresentation, TransitionPresentationComponentProps } from "@remotion/transitions";
import { StoryboardSceneProps, TransitionName } from "../schema";

/**
 * Custom fluid TransitionSeries presentations inspired by viral comic Shorts.
 * Both entering and exiting scenes overlap directly: ZERO black frames during transitions.
 */

type EmptyProps = Record<string, never>;

const makeBlurSlide = (
  dir: "left" | "right" | "up" | "down"
): TransitionPresentation<EmptyProps> => ({
  props: {},
  component: ({
    children,
    presentationDirection,
    presentationProgress,
  }: TransitionPresentationComponentProps<EmptyProps>) => {
    const p = Easing.inOut(Easing.cubic)(presentationProgress);
    const isEnter = presentationDirection === "entering";
    const shift = isEnter ? 1 - p : -p;
    const axisX = dir === "left" ? 1 : dir === "right" ? -1 : 0;
    const axisY = dir === "up" ? 1 : dir === "down" ? -1 : 0;
    const tx = axisX * shift * 100;
    const ty = axisY * shift * 100;
    const blur = Math.sin(presentationProgress * Math.PI) * 20;
    return (
      <AbsoluteFill
        style={{
          transform: `translate3d(${tx.toFixed(2)}%, ${ty.toFixed(2)}%, 0) scale(${(1 + Math.sin(presentationProgress * Math.PI) * 0.04).toFixed(4)})`,
          filter: blur > 0.3 ? `blur(${blur.toFixed(1)}px)` : undefined,
        }}
      >
        {children}
      </AbsoluteFill>
    );
  },
});

const makeZoomBlur = (mode: "in" | "out"): TransitionPresentation<EmptyProps> => ({
  props: {},
  component: ({
    children,
    presentationDirection,
    presentationProgress,
  }: TransitionPresentationComponentProps<EmptyProps>) => {
    const isEnter = presentationDirection === "entering";
    const p = Easing.inOut(Easing.cubic)(presentationProgress);
    const scale =
      mode === "in"
        ? isEnter
          ? interpolate(p, [0, 1], [0.72, 1.0])
          : interpolate(p, [0, 1], [1.0, 1.48])
        : isEnter
          ? interpolate(p, [0, 1], [1.38, 1.0])
          : interpolate(p, [0, 1], [1.0, 0.72]);
    const opacity = isEnter ? interpolate(p, [0, 0.45, 1], [0, 0.85, 1]) : interpolate(p, [0, 0.55, 1], [1, 0.7, 0]);
    const blur = Math.sin(presentationProgress * Math.PI) * 18;
    return (
      <AbsoluteFill
        style={{
          transform: `scale(${scale.toFixed(4)})`,
          opacity,
          filter: blur > 0.3 ? `blur(${blur.toFixed(1)}px)` : undefined,
        }}
      >
        {children}
      </AbsoluteFill>
    );
  },
});

const makeSpinBlur = (sign: 1 | -1): TransitionPresentation<EmptyProps> => ({
  props: {},
  component: ({
    children,
    presentationDirection,
    presentationProgress,
  }: TransitionPresentationComponentProps<EmptyProps>) => {
    const isEnter = presentationDirection === "entering";
    const p = Easing.inOut(Easing.cubic)(presentationProgress);
    const rot = isEnter ? sign * -16 * (1 - p) : sign * 16 * p;
    const scale = 1 + Math.sin(presentationProgress * Math.PI) * 0.16;
    const opacity = isEnter ? interpolate(p, [0, 0.5, 1], [0, 0.9, 1]) : 1 - p * 0.95;
    const blur = Math.sin(presentationProgress * Math.PI) * 16;
    return (
      <AbsoluteFill
        style={{
          transform: `rotate(${rot.toFixed(2)}deg) scale(${scale.toFixed(4)})`,
          opacity,
          filter: blur > 0.3 ? `blur(${blur.toFixed(1)}px)` : undefined,
        }}
      >
        {children}
      </AbsoluteFill>
    );
  },
});

const panelPopInPresentation: TransitionPresentation<EmptyProps> = {
  props: {},
  component: ({
    children,
    presentationDirection,
    presentationProgress,
  }: TransitionPresentationComponentProps<EmptyProps>) => {
    const isEnter = presentationDirection === "entering";
    if (!isEnter) {
      return (
        <AbsoluteFill
          style={{
            transform: `scale(${(1 - presentationProgress * 0.05).toFixed(4)})`,
            opacity: 1 - presentationProgress * 0.4,
            filter: `blur(${(presentationProgress * 8).toFixed(1)}px)`,
          }}
        >
          {children}
        </AbsoluteFill>
      );
    }
    const p = Easing.out(Easing.back(1.35))(presentationProgress);
    const scale = 0.78 + p * 0.22;
    return (
      <AbsoluteFill
        style={{
          transform: `scale(${scale.toFixed(4)})`,
          opacity: interpolate(presentationProgress, [0, 0.3, 1], [0, 1, 1]),
        }}
      >
        {children}
      </AbsoluteFill>
    );
  },
};

const glitchCutPresentation: TransitionPresentation<EmptyProps> = {
  props: {},
  component: ({
    children,
    presentationDirection,
    presentationProgress,
  }: TransitionPresentationComponentProps<EmptyProps>) => {
    const isEnter = presentationDirection === "entering";
    const env = Math.sin(presentationProgress * Math.PI);
    const jitterX = Math.sin(presentationProgress * 46) * env * 28;
    const skewX = Math.cos(presentationProgress * 37) * env * 6;
    const show = isEnter ? presentationProgress >= 0.45 : presentationProgress < 0.55;
    return (
      <AbsoluteFill
        style={{
          transform: `translate3d(${jitterX.toFixed(1)}px, 0, 0) skewX(${skewX.toFixed(1)}deg) scale(${(1 + env * 0.04).toFixed(3)})`,
          opacity: show ? 1 : 0,
          filter: env > 0.2 ? `contrast(${(1 + env * 0.4).toFixed(2)}) saturate(${(1 + env * 0.6).toFixed(2)})` : undefined,
        }}
      >
        {children}
      </AbsoluteFill>
    );
  },
};

const zoomPunchPresentation: TransitionPresentation<EmptyProps> = {
  props: {},
  component: ({
    children,
    presentationDirection,
    presentationProgress,
  }: TransitionPresentationComponentProps<EmptyProps>) => {
    const isEnter = presentationDirection === "entering";
    const p = Easing.out(Easing.cubic)(presentationProgress);
    const scale = isEnter ? interpolate(p, [0, 1], [1.09, 1.0]) : interpolate(p, [0, 1], [1.0, 0.96]);
    const opacity = isEnter ? interpolate(p, [0, 0.35, 1], [0, 1, 1]) : 1 - p * 0.5;
    return (
      <AbsoluteFill style={{ transform: `scale(${scale.toFixed(4)})`, opacity }}>
        {children}
      </AbsoluteFill>
    );
  },
};

const flashImpactPresentation: TransitionPresentation<EmptyProps> = {
  props: {},
  component: ({
    children,
    presentationDirection,
    presentationProgress,
  }: TransitionPresentationComponentProps<EmptyProps>) => {
    const isEnter = presentationDirection === "entering";
    const flash = Math.sin(presentationProgress * Math.PI);
    const show = isEnter ? presentationProgress >= 0.35 : presentationProgress < 0.65;
    const scale = isEnter ? interpolate(presentationProgress, [0.35, 1], [1.1, 1.0], { extrapolateLeft: "clamp", extrapolateRight: "clamp" }) : 1.0;
    return (
      <AbsoluteFill style={{ opacity: show ? 1 : 0, transform: `scale(${scale.toFixed(4)})` }}>
        {children}
        {isEnter ? (
          <AbsoluteFill style={{ backgroundColor: "#FFFFFF", opacity: flash * 0.85, pointerEvents: "none" }} />
        ) : null}
      </AbsoluteFill>
    );
  },
};

export function getTransitionPresentation(
  tType: TransitionName
): TransitionPresentation<EmptyProps> | null {
  switch (tType) {
    case "cut":
      return null;
    case "zoom-punch":
      return zoomPunchPresentation;
    case "blur-slide-left":
    case "whip-pan-left":
      return makeBlurSlide("left");
    case "blur-slide-right":
    case "whip-pan-right":
      return makeBlurSlide("right");
    case "blur-slide-up":
    case "whip-pan-up":
      return makeBlurSlide("up");
    case "blur-slide-down":
    case "whip-pan-down":
      return makeBlurSlide("down");
    case "zoom-blur-in":
      return makeZoomBlur("in");
    case "zoom-blur-out":
      return makeZoomBlur("out");
    case "spin-blur-cw":
      return makeSpinBlur(1);
    case "spin-blur-ccw":
      return makeSpinBlur(-1);
    case "panel-pop-in":
      return panelPopInPresentation;
    case "glitch-cut":
      return glitchCutPresentation;
    case "flash-impact":
      return flashImpactPresentation;
    case "shake":
      return zoomPunchPresentation;
    default:
      return null;
  }
}

export function getTransitionFrames(scene: StoryboardSceneProps): number {
  const t = scene.transition_in;
  if (t === "cut") return 0;
  const fallback =
    t === "zoom-punch" || t === "shake"
      ? 5
      : t === "glitch-cut" || t === "flash-impact"
        ? 6
        : t === "panel-pop-in"
          ? 8
          : 10;
  return Math.max(2, Math.min(18, scene.transition_duration_frames || fallback));
}

/**
 * Per-scene entry wrapper for impact shake (kept inside TransitionSeries.Sequence).
 */
export const SceneImpactFX: React.FC<{ scene: StoryboardSceneProps; children: React.ReactNode }> = ({
  scene,
  children,
}) => {
  const frame = useCurrentFrame();
  if (scene.transition_in !== "shake" || frame >= 7) {
    return <>{children}</>;
  }
  const decay = 1 - frame / 7;
  const pattern = [1, -1, 0.78, -0.62, 0.42, -0.22, 0];
  const amp = pattern[Math.min(frame, pattern.length - 1)] * decay;
  return (
    <AbsoluteFill
      style={{
        transform: `translate3d(${(amp * 20).toFixed(1)}px, ${(-amp * 14).toFixed(1)}px, 0) scale(1.04)`,
      }}
    >
      {children}
    </AbsoluteFill>
  );
};
