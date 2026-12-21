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
import timeline from "../src_timeline_ime_knows.json";

const FONT_STACK =
  '"Hiragino Sans", "Hiragino Kaku Gothic ProN", "Noto Sans JP", -apple-system, BlinkMacSystemFont, sans-serif';

interface TimedText {
  text_so_far: string;
  at_sec: number;
}

function resolveSteps(steps: TimedText[], sec: number): string {
  let cur = "";
  for (const s of steps) {
    if (sec >= s.at_sec) {
      cur = s.text_so_far;
    } else {
      break;
    }
  }
  return cur;
}

export const ImeKnowsSecret: React.FC = () => {
  const frame = useCurrentFrame();
  const { fps } = useVideoConfig();
  const sec = frame / fps;

  const isFreezeWindow = sec >= 1.95 && sec < 3.2;
  const showBetrayalIme = sec >= timeline.betrayal_pop_sec && sec < timeline.panic_clear_sec;
  const isPanicClearing = sec >= timeline.panic_clear_sec && sec < timeline.safe_commit_sec;
  const hasSafeCommitted = sec >= timeline.safe_commit_sec && sec < timeline.safe_send_sec;
  const hasSafeSent = sec >= timeline.safe_send_sec && sec < 7.94;

  // Seamless loop fade to exact Frame 0 background still on last 4 frames (7.93..8.00s) so Frame 0 === Frame 479!
  const seamStillOpacity =
    frame === 0
      ? 1
      : frame >= 474
        ? interpolate(frame, [474, 479], [0, 1], { extrapolateLeft: "clamp", extrapolateRight: "clamp" })
        : 0;

  let currentInput = "";
  let showUnderline = false;
  if (sec < timeline.panic_clear_sec) {
    currentInput = resolveSteps(timeline.kana_steps, sec);
    showUnderline = currentInput.length > 0;
  } else if (isPanicClearing) {
    const rem = Math.max(
      0,
      4 - Math.floor(((sec - timeline.panic_clear_sec) / 0.34) * 4)
    );
    currentInput = timeline.kana_steps[3].text_so_far.slice(0, rem);
  } else if (hasSafeCommitted) {
    currentInput = timeline.safe_candidate;
  }

  const betrayalPop = showBetrayalIme
    ? spring({
        frame: Math.max(0, frame - Math.round(timeline.betrayal_pop_sec * fps)),
        fps,
        config: { damping: 15, stiffness: 280, mass: 0.65 },
      })
    : 0;

  const safeSentPop = hasSafeSent
    ? spring({
        frame: Math.max(0, frame - Math.round(timeline.safe_send_sec * fps)),
        fps,
        config: { damping: 17, stiffness: 260, mass: 0.68 },
      })
    : 0;

  const cardTensionScale = showBetrayalIme
    ? interpolate(
        sec,
        [timeline.betrayal_pop_sec, timeline.betrayal_pop_sec + 0.14, 3.2],
        [1.0, 1.018, 1.01],
        { extrapolateLeft: "clamp", extrapolateRight: "clamp", easing: Easing.out(Easing.cubic) }
      )
    : 1.0;

  const cursorVisible = frame > 0 && frame < 478 && !isFreezeWindow && Math.floor(frame / 20) % 2 === 0;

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

      {/* Real Moving Rain & Neon Taxi Background that LITERALLY FREEZES IN TIME during 1.95..3.20s betrayal! */}
      <AbsoluteFill>
        {sec < 1.95 ? (
          <Sequence from={0} durationInFrames={Math.round(1.95 * fps)}>
            <OffthreadVideo
              src={staticFile(timeline.bg_video)}
              muted
              style={{
                width: "100%",
                height: "100%",
                objectFit: "cover",
                filter: "brightness(0.72)",
                transform: "scale(1.04)",
              }}
            />
          </Sequence>
        ) : isFreezeWindow ? (
          <Img
            src={staticFile(timeline.bg_image)}
            style={{
              width: "100%",
              height: "100%",
              objectFit: "cover",
              filter: "brightness(0.68)",
              transform: "scale(1.04)",
            }}
          />
        ) : (
          <Sequence from={Math.round(3.2 * fps)} durationInFrames={Math.round(4.8 * fps)}>
            <OffthreadVideo
              src={staticFile(timeline.bg_video)}
              playbackRate={0.8}
              muted
              style={{
                width: "100%",
                height: "100%",
                objectFit: "cover",
                filter: "brightness(0.72)",
                transform: "scale(1.04)",
              }}
            />
          </Sequence>
        )}

        {seamStillOpacity > 0 ? (
          <Img
            src={staticFile(timeline.bg_image)}
            style={{
              position: "absolute",
              inset: 0,
              width: "100%",
              height: "100%",
              objectFit: "cover",
              filter: "brightness(0.72)",
              transform: "scale(1.04)",
              opacity: seamStillOpacity,
            }}
          />
        ) : null}

        <div
          style={{
            position: "absolute",
            inset: 0,
            background:
              "linear-gradient(180deg, rgba(10,10,12,0.44) 0%, rgba(10,10,12,0.20) 45%, rgba(10,10,12,0.66) 100%)",
          }}
        />
      </AbsoluteFill>

      {/* Non-overlapping Flex Column Stack strictly inside G8 Safe Zone (x: 84..888, y: 236..1260) */}
      <div
        style={{
          position: "absolute",
          left: 84,
          top: 236,
          width: 804,
          display: "flex",
          flexDirection: "column",
          gap: 22,
        }}
      >
        <div
          data-safe-zone="critical"
          style={{
            width: "100%",
            boxSizing: "border-box",
            backgroundColor: "#111113",
            border: "1.5px solid #2C2C2E",
            borderRadius: 28,
            padding: "16px 26px",
            display: "flex",
            justifyContent: "space-between",
            alignItems: "center",
            boxShadow: "0 16px 40px rgba(0,0,0,0.65)",
          }}
        >
          <span
            style={{
              fontSize: 44,
              fontWeight: 900,
              fontVariantNumeric: "tabular-nums",
              color: "#F5F5F7",
            }}
          >
            {timeline.clock}
          </span>
          <span
            style={{
              fontSize: 36,
              fontWeight: 800,
              color: "#D1D1D6",
              whiteSpace: "nowrap",
            }}
          >
            {timeline.context_badge}
          </span>
        </div>

        <div
          data-safe-zone="critical"
          style={{
            width: "100%",
            boxSizing: "border-box",
            backgroundColor: "#111113",
            border: showBetrayalIme ? "2px solid #FFB340" : "1.5px solid #2C2C2E",
            borderRadius: 38,
            padding: "26px 30px 30px",
            display: "flex",
            flexDirection: "column",
            gap: 20,
            boxShadow: "0 30px 76px rgba(0,0,0,0.8)",
            transform: `scale(${cardTensionScale})`,
          }}
        >
          <div
            style={{
              display: "flex",
              alignItems: "center",
              gap: 18,
              paddingBottom: 16,
              borderBottom: "1px solid #2C2C2E",
            }}
          >
            <div
              style={{
                width: 60,
                height: 60,
                borderRadius: "50%",
                backgroundColor: "#F5F5F7",
                color: "#111113",
                display: "flex",
                alignItems: "center",
                justifyContent: "center",
                fontSize: 36,
                fontWeight: 900,
              }}
            >
              {timeline.partner_initial}
            </div>
            <span style={{ fontSize: 40, fontWeight: 800, color: "#F5F5F7" }}>
              {timeline.partner_name}
            </span>
          </div>

          <div
            style={{
              alignSelf: "flex-start",
              display: "flex",
              alignItems: "flex-end",
              gap: 14,
            }}
          >
            <div
              style={{
                backgroundColor: "#1C1C1E",
                border: "1.5px solid #3A3A3C",
                color: "#F5F5F7",
                padding: "20px 26px",
                borderRadius: "28px 28px 28px 8px",
                fontSize: 56,
                fontWeight: 800,
                lineHeight: 1.32,
                wordBreak: "keep-all",
              }}
            >
              {timeline.incoming_message}
            </div>
            <span style={{ fontSize: 36, fontWeight: 700, color: "#D1D1D6" }}>
              {timeline.incoming_time}
            </span>
          </div>

          {hasSafeSent ? (
            <div
              style={{
                alignSelf: "flex-end",
                backgroundColor: "#F5F5F7",
                color: "#111113",
                padding: "22px 30px",
                borderRadius: "28px 28px 8px 28px",
                fontSize: 58,
                fontWeight: 900,
                lineHeight: 1.32,
                wordBreak: "keep-all",
                opacity: safeSentPop,
                transform: `translateY(${(1 - safeSentPop) * 22}px)`,
              }}
            >
              {timeline.safe_candidate}
            </div>
          ) : (
            <div style={{ display: "flex", flexDirection: "column", gap: 16 }}>
              <div
                style={{
                  backgroundColor: "#1C1C1E",
                  border: isPanicClearing ? "2.5px solid #FF8A80" : "2px solid #3A3A3C",
                  borderRadius: 26,
                  padding: "22px 26px",
                  minHeight: 114,
                  display: "flex",
                  alignItems: "center",
                }}
              >
                {currentInput ? (
                  <span
                    style={{
                      fontSize: 58,
                      fontWeight: 800,
                      color: "#F5F5F7",
                      textDecorationLine: showUnderline ? "underline" : "none",
                      textDecorationStyle: showUnderline ? "dotted" : "solid",
                      textUnderlineOffset: "10px",
                      wordBreak: "keep-all",
                    }}
                  >
                    {currentInput}
                    {cursorVisible ? (
                      <span
                        style={{
                          display: "inline-block",
                          width: 5,
                          height: 54,
                          backgroundColor: "#7CC4FF",
                          marginLeft: 6,
                          verticalAlign: "text-bottom",
                        }}
                      />
                    ) : null}
                  </span>
                ) : (
                  <span style={{ fontSize: 56, fontWeight: 700, color: "#D1D1D6" }}>
                    {timeline.placeholder_text}
                  </span>
                )}
              </div>

              {showBetrayalIme ? (
                <div
                  style={{
                    display: "flex",
                    flexDirection: "column",
                    gap: 12,
                    opacity: betrayalPop,
                    transform: `scale(${0.95 + 0.05 * betrayalPop})`,
                    transformOrigin: "left top",
                  }}
                >
                  <span
                    style={{
                      alignSelf: "flex-start",
                      fontSize: 36,
                      fontWeight: 900,
                      color: "#FFB340",
                    }}
                  >
                    {timeline.ime_history_tag}
                  </span>
                  <div
                    style={{
                      backgroundColor: "#F5F5F7",
                      color: "#111113",
                      padding: "20px 26px",
                      borderRadius: 22,
                      fontSize: 60,
                      fontWeight: 900,
                      lineHeight: 1.32,
                      wordBreak: "keep-all",
                    }}
                  >
                    {timeline.betrayal_candidate}
                  </div>
                  <div
                    style={{
                      alignSelf: "flex-start",
                      backgroundColor: "#1C1C1E",
                      border: "1.5px solid #3A3A3C",
                      color: "#D1D1D6",
                      padding: "12px 22px",
                      borderRadius: 18,
                      fontSize: 44,
                      fontWeight: 800,
                      whiteSpace: "nowrap",
                    }}
                  >
                    {timeline.safe_candidate}
                  </div>
                </div>
              ) : null}
            </div>
          )}
        </div>
      </div>
    </AbsoluteFill>
  );
};
