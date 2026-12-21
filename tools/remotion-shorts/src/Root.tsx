import React from "react";
import { Composition } from "remotion";
import { DraftFourTimes } from "./DraftFourTimes";
import { ImeKnowsSecret } from "./ImeKnowsSecret";
import { MetAgainReunion } from "./MetAgainReunion";
import { SafeZoneAudit } from "./SafeZoneAudit";

const WrappedDraft: React.FC<{ g8Audit?: boolean }> = ({ g8Audit }) => (
  <SafeZoneAudit g8Audit={g8Audit}>
    <DraftFourTimes />
  </SafeZoneAudit>
);

const WrappedReunion: React.FC<{ g8Audit?: boolean }> = ({ g8Audit }) => (
  <SafeZoneAudit g8Audit={g8Audit}>
    <MetAgainReunion />
  </SafeZoneAudit>
);

const WrappedIme: React.FC<{ g8Audit?: boolean }> = ({ g8Audit }) => (
  <SafeZoneAudit g8Audit={g8Audit}>
    <ImeKnowsSecret />
  </SafeZoneAudit>
);

export const RemotionRoot: React.FC = () => {
  return (
    <>
      <Composition
        id="DraftFourTimes"
        component={WrappedDraft}
        durationInFrames={15 * 60}
        fps={60}
        width={1080}
        height={1920}
      />
      <Composition
        id="MetAgainReunion"
        component={WrappedReunion}
        durationInFrames={14 * 60}
        fps={60}
        width={1080}
        height={1920}
      />
      <Composition
        id="ImeKnowsSecret"
        component={WrappedIme}
        durationInFrames={8 * 60}
        fps={60}
        width={1080}
        height={1920}
      />
    </>
  );
};
