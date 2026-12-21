import React from "react";
import {
  AbsoluteFill,
  Audio,
  Easing,
  Img,
  OffthreadVideo,
  Sequence,
  interpolate,
  spring,
  staticFile,
  useCurrentFrame,
  useVideoConfig,
} from "remotion";
import timeline from "../src_timeline_met_again.json";

const FONT_STACK =
  '"Hiragino Sans", "Hiragino Kaku Gothic ProN", "Noto Sans JP", -apple-system, BlinkMacSystemFont, sans-serif';

export const MetAgainReunion: React.FC = () => {
  const frame = useCurrentFrame();
  const { fps } = useVideoConfig();
  const sec = frame / fps;

  const isHook = sec < 1.4;
  const isMaleExcuse = sec >= 1.4 && sec < 3.5;
  const isFemaleExcuse = sec >= 3.5 && sec < 5.8;
  const isStoreMatchCut = sec >= 5.8 && sec < 9.2;
  const isArrivalWhip = sec >= 9.2 && sec < 9.75;
  const isReunionEnd = sec >= 9.75;
  const isFreezeSilence = sec >= 9.75 && sec < 11.0;
  const isPunchline = sec >= 11.0 && sec < 13.91;

  // Seamless Loop Geometry for prop_reunion_hands_freeze.jpg:
  // Frame 0 (sec=0.0): scale=1.04, translate(0px, -12px), NO overlay card!
  // Hook push (0.0..1.4s): moves continuously to scale=1.18, translate(-20px, 22px)!
  // Freeze (9.75..11.0s): locks dead-still at scale=1.18, translate(20px, 22px)!
  // Return (11.0..13.9833s = frame 839): moves smoothly back to EXACT scale=1.04, translate(0px, -12px) with NO overlay card on frame 839!
  const hookProg = interpolate(sec, [0, 1.4], [0, 1], {
    extrapolateLeft: "clamp",
    extrapolateRight: "clamp",
  });
  const returnProg = interpolate(sec, [11.0, 839 / 60], [0, 1], {
    extrapolateLeft: "clamp",
    extrapolateRight: "clamp",
  });

  const handsScale = isHook
    ? 1.04 + 0.14 * hookProg
    : isFreezeSilence
      ? 1.18
      : 1.18 - 0.14 * returnProg;
  const handsX = isHook
    ? -20 * hookProg
    : isFreezeSilence
      ? 20
      : 20 * (1 - returnProg);
  const handsY = isHook
    ? -12 + 34 * hookProg
    : isFreezeSilence
      ? 22
      : 22 - 34 * returnProg;

  const malePop = isMaleExcuse
    ? spring({
        frame: Math.max(0, frame - Math.round(1.4 * fps)),
        fps,
        config: { damping: 16, stiffness: 280, mass: 0.65 },
      })
    : 0;

  const femalePop = isFemaleExcuse
    ? spring({
        frame: Math.max(0, frame - Math.round(3.5 * fps)),
        fps,
        config: { damping: 16, stiffness: 280, mass: 0.65 },
      })
    : 0;

  const isFemalePhoneTurn = sec >= 7.5;
  const maleTapActive = sec >= 7.0 && sec < 7.5;
  const femaleTapActive = sec >= 8.5 && sec < 9.2;
  const cardHighlighted = maleTapActive || femaleTapActive;

  const tapRippleProg =
    sec >= 7.0 && sec < 7.45
      ? interpolate(sec, [7.0, 7.45], [0, 1], { extrapolateLeft: "clamp", extrapolateRight: "clamp" })
      : sec >= 8.5 && sec < 8.95
        ? interpolate(sec, [8.5, 8.95], [0, 1], { extrapolateLeft: "clamp", extrapolateRight: "clamp" })
        : 0;

  const storeCardEnter = isStoreMatchCut
    ? spring({
        frame: Math.max(0, frame - Math.round(5.8 * fps)),
        fps,
        config: { damping: 18, stiffness: 260, mass: 0.7 },
      })
    : 0;

  const punchPop = isPunchline
    ? spring({
        frame: Math.max(0, frame - Math.round(11.0 * fps)),
        fps,
        config: { damping: 16, stiffness: 270, mass: 0.72 },
      })
    : 0;

  const st = timeline.target_store;

  return (
    <AbsoluteFill
      style={{
        backgroundColor: "#0a0a0c",
        fontFamily: FONT_STACK,
        color: "#F5F5F7",
        overflow: "hidden",
      }}
    >
      <Audio src={staticFile(timeline.audio_file)} />

      {/* SCENE 1 & SCENE 6/7: Reunion Hands Freeze + Mutual Expose Payoff */}
      {(isHook || isReunionEnd) && (
        <AbsoluteFill>
          <Img
            src={staticFile("assets/prop_reunion_hands_freeze.jpg")}
            style={{
              width: "100%",
              height: "100%",
              objectFit: "cover",
              transform: `scale(${handsScale}) translate(${handsX}px, ${handsY}px)`,
            }}
          />
          <div
            style={{
              position: "absolute",
              inset: 0,
              background:
                "linear-gradient(180deg, rgba(10,10,12,0.40) 0%, rgba(10,10,12,0.14) 45%, rgba(10,10,12,0.64) 100%)",
            }}
          />

          {/* Cold-Open Hook Card inside G8 Safe Zone (x: 84..888, y: 980..1150) */}
          {sec >= 0.10 && sec < 1.34 ? (
            <div
              data-safe-zone="critical"
              style={{
                position: "absolute",
                left: 84,
                top: 980,
                width: 804,
                boxSizing: "border-box",
                backgroundColor: "#111113",
                border: "2px solid #F5F5F7",
                borderRadius: 34,
                padding: "28px 34px",
                textAlign: "center",
                fontSize: 64,
                fontWeight: 900,
                color: "#F5F5F7",
                boxShadow: "0 26px 64px rgba(0,0,0,0.78)",
                wordBreak: "keep-all",
              }}
            >
              {timeline.hook_line}
            </div>
          ) : null}

          {/* Payoff Mutual Expose Card inside G8 Safe Zone (x: 84..888, y: 850..1240) */}
          {isPunchline ? (
            <div
              data-safe-zone="critical"
              style={{
                position: "absolute",
                left: 84,
                top: 850,
                width: 804,
                boxSizing: "border-box",
                backgroundColor: "#111113",
                border: "2px solid #F5F5F7",
                borderRadius: 36,
                padding: "28px 32px",
                display: "flex",
                flexDirection: "column",
                gap: 20,
                boxShadow: "0 28px 72px rgba(0,0,0,0.82)",
                transform: `scale(${0.94 + 0.06 * punchPop})`,
              }}
            >
              <div
                style={{
                  alignSelf: "flex-start",
                  backgroundColor: "#1C1C1E",
                  borderLeft: "6px solid #FF8FA3",
                  padding: "18px 26px",
                  borderRadius: 22,
                  fontSize: 60,
                  fontWeight: 900,
                  color: "#F5F5F7",
                  wordBreak: "keep-all",
                }}
              >
                {timeline.punchline_male}
              </div>
              <div
                style={{
                  alignSelf: "flex-end",
                  backgroundColor: "#F5F5F7",
                  color: "#111113",
                  padding: "18px 26px",
                  borderRadius: 22,
                  fontSize: 60,
                  fontWeight: 900,
                  wordBreak: "keep-all",
                }}
              >
                {timeline.punchline_female}
              </div>
            </div>
          ) : null}
        </AbsoluteFill>
      )}

      {/* SCENE 2 & 3: 40m Earlier Venue #1 - Real Moving Toast B-Roll (playbackRate 0.86 covers full 4.4s!) */}
      {(isMaleExcuse || isFemaleExcuse) && (
        <AbsoluteFill>
          <Sequence from={Math.round(1.4 * fps)} durationInFrames={Math.round(4.4 * fps)}>
            <OffthreadVideo
              src={staticFile("assets/broll_lounge_toast_pov.mp4")}
              playbackRate={0.86}
              muted
              style={{
                width: "100%",
                height: "100%",
                objectFit: "cover",
                filter: "brightness(0.68)",
              }}
            />
          </Sequence>

          <div
            data-safe-zone="critical"
            style={{
              position: "absolute",
              left: 84,
              top: 248,
              backgroundColor: "#111113",
              border: "1.5px solid #2C2C2E",
              borderRadius: 999,
              padding: "14px 30px",
              fontSize: 38,
              fontWeight: 800,
              color: "#F5F5F7",
              boxShadow: "0 14px 36px rgba(0,0,0,0.65)",
            }}
          >
            {timeline.flashback_badge}
          </div>

          {isMaleExcuse ? (
            <div
              data-safe-zone="critical"
              style={{
                position: "absolute",
                left: 84,
                top: 620,
                width: 804,
                boxSizing: "border-box",
                backgroundColor: "#111113",
                border: "2px solid #7CC4FF",
                borderRadius: 36,
                padding: "32px 34px",
                display: "flex",
                flexDirection: "column",
                gap: 18,
                boxShadow: "0 28px 68px rgba(0,0,0,0.78)",
                transform: `scale(${0.95 + 0.05 * malePop})`,
              }}
            >
              <span
                style={{
                  alignSelf: "flex-start",
                  backgroundColor: "#1C1C1E",
                  color: "#7CC4FF",
                  padding: "8px 22px",
                  borderRadius: 999,
                  fontSize: 38,
                  fontWeight: 800,
                }}
              >
                {timeline.male_role_badge}
              </span>
              <div
                style={{
                  fontSize: 60,
                  fontWeight: 900,
                  lineHeight: 1.35,
                  color: "#F5F5F7",
                  wordBreak: "keep-all",
                }}
              >
                {timeline.male_excuse}
              </div>
            </div>
          ) : (
            <div
              data-safe-zone="critical"
              style={{
                position: "absolute",
                left: 84,
                top: 620,
                width: 804,
                boxSizing: "border-box",
                backgroundColor: "#111113",
                border: "2px solid #FF8FA3",
                borderRadius: 36,
                padding: "32px 34px",
                display: "flex",
                flexDirection: "column",
                gap: 18,
                boxShadow: "0 28px 68px rgba(0,0,0,0.78)",
                transform: `scale(${0.95 + 0.05 * femalePop})`,
              }}
            >
              <span
                style={{
                  alignSelf: "flex-start",
                  backgroundColor: "#1C1C1E",
                  color: "#FF8FA3",
                  padding: "8px 22px",
                  borderRadius: 999,
                  fontSize: 38,
                  fontWeight: 800,
                }}
              >
                {timeline.female_role_badge}
              </span>
              <div
                style={{
                  fontSize: 60,
                  fontWeight: 900,
                  lineHeight: 1.35,
                  color: "#F5F5F7",
                  wordBreak: "keep-all",
                }}
              >
                {timeline.female_excuse}
              </div>
            </div>
          )}
        </AbsoluteFill>
      )}

      {/* SCENE 4: Single Large Centered Store Card over Real Moving Shibuya Night Crosswalk B-Roll! */}
      {isStoreMatchCut && (
        <AbsoluteFill>
          <Sequence from={Math.round(5.8 * fps)} durationInFrames={Math.round(3.4 * fps)}>
            <OffthreadVideo
              src={staticFile("assets/broll_neon_crosswalk_rush.mp4")}
              muted
              style={{
                width: "100%",
                height: "100%",
                objectFit: "cover",
                filter: "brightness(0.62)",
              }}
            />
          </Sequence>

          <div
            style={{
              position: "absolute",
              left: 84,
              top: 248,
              width: 804,
              display: "flex",
              flexDirection: "column",
              gap: 24,
            }}
          >
            <div
              data-safe-zone="critical"
              style={{
                alignSelf: "flex-start",
                backgroundColor: isFemalePhoneTurn ? "#FF8FA3" : "#7CC4FF",
                color: "#111113",
                padding: "12px 28px",
                borderRadius: 999,
                fontSize: 40,
                fontWeight: 900,
                boxShadow: "0 14px 36px rgba(0,0,0,0.65)",
              }}
            >
              {isFemalePhoneTurn ? timeline.female_phone_badge : timeline.male_phone_badge}
            </div>

            <div
              data-safe-zone="critical"
              style={{
                width: "100%",
                boxSizing: "border-box",
                backgroundColor: "#111113",
                border: cardHighlighted ? "3px solid #F5F5F7" : "1.5px solid #2C2C2E",
                borderRadius: 40,
                padding: "34px 34px 32px",
                display: "flex",
                flexDirection: "column",
                gap: 24,
                boxShadow: "0 32px 80px rgba(0,0,0,0.84)",
                transform: `scale(${(0.96 + 0.04 * storeCardEnter) * (cardHighlighted ? 1.012 : 1.0)})`,
              }}
            >
              <div
                style={{
                  display: "flex",
                  justifyContent: "space-between",
                  alignItems: "center",
                  paddingBottom: 16,
                  borderBottom: "1px solid #2C2C2E",
                }}
              >
                <span style={{ fontSize: 38, fontWeight: 800, color: "#F5F5F7" }}>
                  {timeline.navi_brand_label}
                </span>
              </div>

              <div
                style={{
                  fontSize: 56,
                  fontWeight: 900,
                  lineHeight: 1.3,
                  color: "#F5F5F7",
                  wordBreak: "keep-all",
                }}
              >
                {st.seo_name}
              </div>

              <div
                style={{
                  backgroundColor: "#1C1C1E",
                  borderRadius: 28,
                  padding: "24px 30px",
                  display: "flex",
                  justifyContent: "space-around",
                  alignItems: "center",
                  position: "relative",
                }}
              >
                <div style={{ display: "flex", flexDirection: "column", alignItems: "center", gap: 6 }}>
                  <span style={{ fontSize: 38, fontWeight: 800, color: "#FF8FA3" }}>
                    {timeline.female_metric_label}
                  </span>
                  <span
                    style={{
                      fontSize: 82,
                      fontWeight: 900,
                      color: "#FF8FA3",
                      fontVariantNumeric: "tabular-nums",
                      lineHeight: 1.05,
                    }}
                  >
                    {st.female}
                  </span>
                </div>

                <div style={{ width: 2, height: 92, backgroundColor: "#3A3A3C" }} />

                <div style={{ display: "flex", flexDirection: "column", alignItems: "center", gap: 6 }}>
                  <span style={{ fontSize: 38, fontWeight: 800, color: "#7CC4FF" }}>
                    {timeline.male_metric_label}
                  </span>
                  <span
                    style={{
                      fontSize: 82,
                      fontWeight: 900,
                      color: "#7CC4FF",
                      fontVariantNumeric: "tabular-nums",
                      lineHeight: 1.05,
                    }}
                  >
                    {st.male}
                  </span>
                </div>

                {tapRippleProg > 0 && tapRippleProg < 1 ? (
                  <div
                    style={{
                      position: "absolute",
                      left: "50%",
                      top: "50%",
                      width: 164,
                      height: 164,
                      marginLeft: -82,
                      marginTop: -82,
                      borderRadius: "50%",
                      border: `5px solid ${isFemalePhoneTurn ? "#FF8FA3" : "#7CC4FF"}`,
                      transform: `scale(${0.4 + tapRippleProg * 1.35})`,
                      opacity: 1 - tapRippleProg,
                    }}
                  />
                ) : null}
              </div>

              <div
                style={{
                  display: "flex",
                  flexDirection: "column",
                  gap: 6,
                  fontSize: 36,
                  fontWeight: 700,
                  color: "#D1D1D6",
                }}
              >
                <span>{st.meta_caption}</span>
                <span>{timeline.citation_note}</span>
              </div>
            </div>
          </div>
        </AbsoluteFill>
      )}

      {/* SCENE 5: Fast 0.55s VIP Lounge Corridor Whip */}
      {isArrivalWhip && (
        <AbsoluteFill>
          <Sequence from={Math.round(9.2 * fps)} durationInFrames={Math.round(0.6 * fps)}>
            <OffthreadVideo
              src={staticFile("assets/broll_vip_lounge_entrance.mp4")}
              startFrom={Math.round(1.0 * fps)}
              playbackRate={1.25}
              muted
              style={{
                width: "100%",
                height: "100%",
                objectFit: "cover",
              }}
            />
          </Sequence>
        </AbsoluteFill>
      )}
    </AbsoluteFill>
  );
};
