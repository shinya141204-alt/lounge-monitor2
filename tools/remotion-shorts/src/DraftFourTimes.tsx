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
import timeline from "../src_timeline_draft4.json";

const FONT_STACK =
  '"Hiragino Sans", "Hiragino Kaku Gothic ProN", "Noto Sans JP", -apple-system, BlinkMacSystemFont, sans-serif';

interface TimedText {
  text_so_far: string;
  at_sec: number;
}

function resolveSteps(steps: TimedText[], sec: number, initial = ""): string {
  let cur = initial;
  for (const s of steps) {
    if (sec >= s.at_sec) {
      cur = s.text_so_far;
    } else {
      break;
    }
  }
  return cur;
}

function lastTriggerDelta(times: number[], sec: number): number {
  let best = 999;
  for (const t of times) {
    if (sec >= t && sec - t < best) {
      best = sec - t;
    }
  }
  return best;
}

export const DraftFourTimes: React.FC = () => {
  const frame = useCurrentFrame();
  const { fps } = useVideoConfig();
  const sec = frame / fps;

  let activeStage = timeline.stages[0];
  let stageIdx = 0;
  for (let i = 0; i < timeline.stages.length; i++) {
    const st = timeline.stages[i];
    if (sec >= st.start_sec && sec < st.end_sec) {
      activeStage = st;
      stageIdx = i;
      break;
    }
  }

  const stageElapsed = Math.max(0, sec - activeStage.start_sec);
  const stageDuration = Math.max(0.2, activeStage.end_sec - activeStage.start_sec);
  const isFreezeWindow = sec >= timeline.read_sec && sec < timeline.reply_sec;

  // Dynamic handheld camera parallax on still morning locations (freezes dead-still during 1.25s read silence!)
  const bgProgress = isFreezeWindow
    ? (timeline.read_sec - activeStage.start_sec) / stageDuration
    : Math.min(1, stageElapsed / stageDuration);
  const dirSign = stageIdx % 2 === 0 ? 1 : -1;
  const bgScale = interpolate(bgProgress, [0, 1], [1.05, 1.21], {
    extrapolateLeft: "clamp",
    extrapolateRight: "clamp",
  });
  const bgTranslateX = interpolate(bgProgress, [0, 1], [-24 * dirSign, 24 * dirSign], {
    extrapolateLeft: "clamp",
    extrapolateRight: "clamp",
  });
  const bgTranslateY = interpolate(bgProgress, [0, 1], [22, -26], {
    extrapolateLeft: "clamp",
    extrapolateRight: "clamp",
  });

  // Resolve current live draft text & IME conversion underline state
  let inputText = "";
  let isSelectAll = false;
  let showImeUnderline = false;

  if (sec < 3.2) {
    if (sec < 2.7) {
      inputText = timeline.d1_full;
      showImeUnderline = true;
    } else {
      inputText = resolveSteps(timeline.del1_steps, sec, timeline.d1_full);
    }
  } else if (sec < 5.8) {
    if (sec < 5.44) {
      inputText = resolveSteps(timeline.d2_steps, sec, timeline.d2_initial);
      showImeUnderline = true;
    } else {
      inputText = resolveSteps(timeline.d2_dels, sec, timeline.d2_full);
    }
  } else if (sec < 8.6) {
    if (sec < timeline.d3_bulk_cut_sec) {
      inputText = resolveSteps(timeline.d3_steps, sec, timeline.d3_steps[0].text_so_far);
      isSelectAll = sec >= timeline.d3_select_all_start;
      showImeUnderline = !isSelectAll;
    } else {
      inputText = "";
    }
  } else if (sec < timeline.send_sec) {
    inputText = resolveSteps(timeline.d4_steps, sec, "");
    showImeUnderline = sec < 9.55;
  } else {
    inputText = "";
  }

  const allTypeTimes = [
    ...timeline.d2_steps.map((s) => s.at_sec),
    ...timeline.d3_steps.map((s) => s.at_sec),
    ...timeline.d4_steps.map((s) => s.at_sec),
  ];
  const allDelTimes = [
    ...timeline.del1_steps.map((s) => s.at_sec),
    ...timeline.d2_dels.map((s) => s.at_sec),
    timeline.d3_bulk_cut_sec,
  ];
  const isDeletingNow = lastTriggerDelta(allDelTimes, sec) < 0.09;
  const isTypingNow = lastTriggerDelta(allTypeTimes, sec) < 0.09;
  const showImeBar = sec < activeStage.ime_active_until_sec && inputText.length > 0 && !isSelectAll;

  const cutPop = spring({
    frame: Math.max(0, frame - Math.round(activeStage.start_sec * fps)),
    fps,
    config: { damping: 17, stiffness: 280, mass: 0.6 },
  });

  const hasSent = sec >= timeline.send_sec;
  const sentMorph = hasSent
    ? spring({
        frame: Math.max(0, frame - Math.round(timeline.send_sec * fps)),
        fps,
        config: { damping: 18, stiffness: 250, mass: 0.68 },
      })
    : 0;

  const isRead = sec >= timeline.read_sec;
  const hasReply = sec >= timeline.reply_sec;
  const replyPop = hasReply
    ? spring({
        frame: Math.max(0, frame - Math.round(timeline.reply_sec * fps)),
        fps,
        config: { damping: 15, stiffness: 270, mass: 0.72 },
      })
    : 0;

  const cardScale = hasReply
    ? interpolate(
        sec,
        [timeline.reply_sec, timeline.reply_sec + 0.12, timeline.reply_sec + 0.45],
        [1.012, 1.024, 1.0],
        { extrapolateLeft: "clamp", extrapolateRight: "clamp", easing: Easing.out(Easing.cubic) }
      )
    : isFreezeWindow
      ? interpolate(sec, [timeline.read_sec, timeline.reply_sec], [1.0, 1.012], {
          extrapolateLeft: "clamp",
          extrapolateRight: "clamp",
        })
      : 1.0;

  const cursorVisible = !isFreezeWindow && (Math.floor(frame / 22) % 2 === 0 || isTypingNow || isDeletingNow);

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

      {/* Full-bleed 4-location morning background (real moving video on D3/D4 + active parallax on D1/D2, frozen on read silence!) */}
      <AbsoluteFill>
        {stageIdx === 2 ? (
          <Sequence from={Math.round(5.8 * fps)} durationInFrames={Math.round(2.8 * fps)}>
            <OffthreadVideo
              src={staticFile("assets/broll_train_window_night_phone.mp4")}
              muted
              style={{
                width: "100%",
                height: "100%",
                objectFit: "cover",
                filter: "brightness(0.72)",
                transform: `scale(${bgScale})`,
              }}
            />
          </Sequence>
        ) : stageIdx === 3 && !isFreezeWindow ? (
          sec < timeline.read_sec ? (
            <Sequence from={Math.round(8.6 * fps)} durationInFrames={Math.round(1.4 * fps)}>
              <OffthreadVideo
                src={staticFile("assets/broll_roastbeef_parfait_closeup.mp4")}
                muted
                style={{
                  width: "100%",
                  height: "100%",
                  objectFit: "cover",
                  filter: "brightness(0.70)",
                  transform: `scale(${bgScale})`,
                }}
              />
            </Sequence>
          ) : (
            <Sequence from={Math.round(11.25 * fps)} durationInFrames={Math.round(3.75 * fps)}>
              <OffthreadVideo
                src={staticFile("assets/broll_roastbeef_parfait_closeup.mp4")}
                playbackRate={0.94}
                muted
                style={{
                  width: "100%",
                  height: "100%",
                  objectFit: "cover",
                  filter: "brightness(0.70)",
                  transform: `scale(${bgScale})`,
                }}
              />
            </Sequence>
          )
        ) : (
          <Img
            src={staticFile(activeStage.bg_image)}
            style={{
              width: "100%",
              height: "100%",
              objectFit: "cover",
              filter: "brightness(0.76)",
              transform: `scale(${bgScale}) translate(${bgTranslateX}px, ${bgTranslateY}px)`,
            }}
          />
        )}
        <div
          style={{
            position: "absolute",
            inset: 0,
            background:
              "linear-gradient(180deg, rgba(10,10,12,0.44) 0%, rgba(10,10,12,0.18) 45%, rgba(10,10,12,0.62) 100%)",
          }}
        />
      </AbsoluteFill>

      {/* Non-overlapping Flex Column Stack strictly inside G8 Safe Zone (x: 84..888, y: 232..1260) */}
      <div
        style={{
          position: "absolute",
          left: 84,
          top: 232,
          width: 804,
          display: "flex",
          flexDirection: "column",
          gap: 22,
        }}
      >
        {/* Top Clock & Location Pill */}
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
            boxShadow: "0 16px 40px rgba(0,0,0,0.62)",
            transform: `scale(${0.98 + 0.02 * cutPop})`,
          }}
        >
          <div style={{ display: "flex", alignItems: "center", gap: 16 }}>
            <span
              style={{
                fontSize: 44,
                fontWeight: 900,
                fontVariantNumeric: "tabular-nums",
                letterSpacing: "-0.02em",
                color: stageIdx > 0 && stageElapsed < 0.38 ? "#FFB340" : "#F5F5F7",
              }}
            >
              {activeStage.clock}
            </span>
            <span
              style={{
                fontSize: 36,
                fontWeight: 700,
                color: "#D1D1D6",
                whiteSpace: "nowrap",
              }}
            >
              {activeStage.location}
            </span>
          </div>

          <span
            style={{
              fontSize: 36,
              fontWeight: 800,
              color: "#111113",
              backgroundColor: "#F5F5F7",
              padding: "6px 18px",
              borderRadius: 999,
              whiteSpace: "nowrap",
            }}
          >
            {activeStage.stage_badge}
          </span>
        </div>

        {/* Main Opaque Apple Dark Instrument Card */}
        <div
          data-safe-zone="critical"
          style={{
            width: "100%",
            boxSizing: "border-box",
            backgroundColor: "#111113",
            border: "1.5px solid #2C2C2E",
            borderRadius: 38,
            padding: "26px 30px 30px",
            display: "flex",
            flexDirection: "column",
            gap: 20,
            boxShadow: "0 30px 76px rgba(0,0,0,0.78)",
            transform: `scale(${cardScale})`,
            transformOrigin: "50% 50%",
          }}
        >
          {/* Partner Header */}
          <div
            style={{
              display: "flex",
              alignItems: "center",
              justifyContent: "space-between",
              paddingBottom: 16,
              borderBottom: "1px solid #2C2C2E",
            }}
          >
            <div style={{ display: "flex", alignItems: "center", gap: 18 }}>
              <div
                style={{
                  width: 62,
                  height: 62,
                  borderRadius: "50%",
                  backgroundColor: "#F5F5F7",
                  color: "#111113",
                  display: "flex",
                  alignItems: "center",
                  justifyContent: "center",
                  fontSize: 36,
                  fontWeight: 900,
                  flexShrink: 0,
                }}
              >
                {timeline.partner_initial}
              </div>
              <div style={{ display: "flex", flexDirection: "column", gap: 2 }}>
                <div
                  style={{
                    fontSize: 40,
                    fontWeight: 800,
                    color: "#F5F5F7",
                    wordBreak: "keep-all",
                  }}
                >
                  {timeline.partner_name}
                </div>
                <div
                  style={{
                    fontSize: 36,
                    fontWeight: 600,
                    color: "#D1D1D6",
                    wordBreak: "keep-all",
                  }}
                >
                  {timeline.partner_sub}
                </div>
              </div>
            </div>
          </div>

          {hasSent ? (
            <div
              style={{
                display: "flex",
                flexDirection: "column",
                gap: 24,
                padding: "8px 0 4px",
              }}
            >
              <div
                style={{
                  alignSelf: "flex-end",
                  display: "flex",
                  flexDirection: "column",
                  alignItems: "flex-end",
                  gap: 8,
                  opacity: sentMorph,
                  transform: `translateY(${(1 - sentMorph) * 40}px) scale(${0.95 + 0.05 * sentMorph})`,
                }}
              >
                <div
                  style={{
                    backgroundColor: "#F5F5F7",
                    color: "#111113",
                    padding: "20px 30px",
                    borderRadius: "30px 30px 8px 30px",
                    fontSize: 56,
                    fontWeight: 800,
                    lineHeight: 1.32,
                    wordBreak: "keep-all",
                    maxWidth: 720,
                  }}
                >
                  {timeline.sent_message}
                </div>
                <div
                  style={{
                    display: "flex",
                    alignItems: "center",
                    gap: 12,
                    fontSize: 36,
                    fontWeight: 800,
                    color: "#D1D1D6",
                  }}
                >
                  {isRead ? (
                    <span style={{ color: "#7CC4FF" }}>{timeline.read_label}</span>
                  ) : null}
                  <span>{timeline.sent_time_label}</span>
                </div>
              </div>

              {hasReply ? (
                <div
                  style={{
                    alignSelf: "flex-start",
                    display: "flex",
                    flexDirection: "column",
                    alignItems: "flex-start",
                    gap: 10,
                    opacity: replyPop,
                    transform: `translateY(${(1 - replyPop) * 24}px) scale(${0.93 + 0.07 * replyPop})`,
                    transformOrigin: "left bottom",
                  }}
                >
                  <div
                    style={{
                      backgroundColor: "#1C1C1E",
                      border: "2px solid #F5F5F7",
                      color: "#F5F5F7",
                      padding: "24px 30px",
                      borderRadius: "30px 30px 30px 8px",
                      fontSize: 60,
                      fontWeight: 900,
                      lineHeight: 1.34,
                      wordBreak: "keep-all",
                      maxWidth: 736,
                    }}
                  >
                    {timeline.punchline_reply}
                  </div>
                </div>
              ) : null}
            </div>
          ) : (
            <div style={{ display: "flex", flexDirection: "column", gap: 16 }}>
              <div
                style={{
                  display: "flex",
                  justifyContent: "space-between",
                  alignItems: "center",
                  minHeight: 46,
                }}
              >
                <span
                  style={{
                    fontSize: 36,
                    fontWeight: 800,
                    color: isDeletingNow ? "#FF8A80" : "#D1D1D6",
                  }}
                >
                  {isDeletingNow ? timeline.deleting_label : timeline.context_badge}
                </span>

                {isSelectAll ? (
                  <span
                    style={{
                      fontSize: 36,
                      fontWeight: 900,
                      backgroundColor: "#F5F5F7",
                      color: "#111113",
                      padding: "6px 18px",
                      borderRadius: 14,
                    }}
                  >
                    {timeline.select_all_label}
                  </span>
                ) : null}
              </div>

              <div
                style={{
                  backgroundColor: "#1C1C1E",
                  border: isDeletingNow
                    ? "2.5px solid #FF8A80"
                    : isSelectAll
                      ? "2.5px solid #7CC4FF"
                      : "2px solid #3A3A3C",
                  borderRadius: 28,
                  padding: "26px 28px",
                  minHeight: 184,
                  display: "flex",
                  alignItems: "center",
                }}
              >
                {inputText ? (
                  <div
                    style={{
                      fontSize: 58,
                      fontWeight: 800,
                      lineHeight: 1.38,
                      color: isSelectAll ? "#111113" : "#F5F5F7",
                      backgroundColor: isSelectAll ? "#7CC4FF" : "transparent",
                      borderRadius: 12,
                      padding: isSelectAll ? "4px 10px" : "0",
                      textDecorationLine: showImeUnderline ? "underline" : "none",
                      textDecorationStyle: showImeUnderline ? "dotted" : "solid",
                      textDecorationColor: "#D1D1D6",
                      textUnderlineOffset: "10px",
                      wordBreak: "keep-all",
                      overflowWrap: "anywhere",
                    }}
                  >
                    {inputText}
                    {!isSelectAll && cursorVisible ? (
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
                  </div>
                ) : (
                  <div
                    style={{
                      fontSize: 56,
                      fontWeight: 700,
                      color: "#D1D1D6",
                      display: "flex",
                      alignItems: "center",
                    }}
                  >
                    {cursorVisible ? (
                      <span
                        style={{
                          display: "inline-block",
                          width: 5,
                          height: 52,
                          backgroundColor: "#7CC4FF",
                          marginRight: 10,
                        }}
                      />
                    ) : null}
                    {timeline.placeholder_text}
                  </div>
                )}
              </div>

              {showImeBar ? (
                <div
                  style={{
                    display: "flex",
                    gap: 14,
                    overflow: "hidden",
                    paddingTop: 4,
                  }}
                >
                  {activeStage.ime_candidates.slice(0, 2).map((cand, idx) => (
                    <div
                      key={cand}
                      style={{
                        backgroundColor: idx === 0 ? "#F5F5F7" : "#1C1C1E",
                        color: idx === 0 ? "#111113" : "#F5F5F7",
                        border: idx === 0 ? "none" : "1.5px solid #3A3A3C",
                        padding: "12px 22px",
                        borderRadius: 18,
                        fontSize: 44,
                        fontWeight: 800,
                        whiteSpace: "nowrap",
                      }}
                    >
                      {cand}
                    </div>
                  ))}
                </div>
              ) : null}
            </div>
          )}
        </div>
      </div>
    </AbsoluteFill>
  );
};
