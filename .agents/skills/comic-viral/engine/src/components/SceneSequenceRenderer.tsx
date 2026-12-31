import React from "react";
import { useVideoConfig } from "remotion";
import { linearTiming, TransitionSeries } from "@remotion/transitions";
import { StoryboardProps } from "../schema";
import { CameraPanel } from "./CameraPanel";
import { VideoClipLayer } from "./VideoClipLayer";
import { getTransitionFrames, getTransitionPresentation, SceneImpactFX } from "./Transitions";

export const SceneSequenceRenderer: React.FC<{
  props: StoryboardProps;
  mode: "blur-card" | "full-bleed";
}> = ({ props, mode }) => {
  const { fps } = useVideoConfig();
  const scenes = props.scenes;

  return (
    <TransitionSeries>
      {scenes.map((scene, idx) => {
        const nextScene = idx < scenes.length - 1 ? scenes[idx + 1] : null;
        const nextTransFrames = nextScene ? getTransitionFrames(nextScene) : 0;
        const baseDur = Math.max(1, Math.round(((scene.end_ms - scene.start_ms) / 1000) * fps));
        // Compensate outgoing transition overlap so every incoming scene lands on the exact audio timestamp!
        const seqDur = baseDur + nextTransFrames;

        const nextPresentation = nextScene ? getTransitionPresentation(nextScene.transition_in) : null;

        return (
          <React.Fragment key={scene.scene_id}>
            <TransitionSeries.Sequence durationInFrames={seqDur}>
              <SceneImpactFX scene={scene}>
                {scene.media_type === "video_clip" ? (
                  <VideoClipLayer scene={scene} />
                ) : (
                  <CameraPanel scene={scene} durationInFrames={seqDur} mode={mode} />
                )}
              </SceneImpactFX>
            </TransitionSeries.Sequence>
            {nextScene && nextPresentation && nextTransFrames > 0 ? (
              <TransitionSeries.Transition
                presentation={nextPresentation}
                timing={linearTiming({ durationInFrames: nextTransFrames })}
              />
            ) : null}
          </React.Fragment>
        );
      })}
    </TransitionSeries>
  );
};
