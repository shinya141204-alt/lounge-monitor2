import React, { useLayoutEffect } from "react";
import { AbsoluteFill, continueRender, delayRender, useCurrentFrame } from "remotion";

export interface AuditWrapperProps {
  g8Audit?: boolean;
  children: React.ReactNode;
}

function parseRgb(str: string): [number, number, number, number] | null {
  const m = str.match(/rgba?\(\s*([\d.]+)\s*,\s*([\d.]+)\s*,\s*([\d.]+)(?:\s*,\s*([\d.]+))?\s*\)/);
  if (!m) return null;
  return [
    Number(m[1]),
    Number(m[2]),
    Number(m[3]),
    m[4] !== undefined ? Number(m[4]) : 1,
  ];
}

function relLum(rgb: [number, number, number]): number {
  const chan = rgb.map((v) => {
    const c = v / 255;
    return c <= 0.03928 ? c / 12.92 : Math.pow((c + 0.055) / 1.055, 2.4);
  });
  return 0.2126 * chan[0] + 0.7152 * chan[1] + 0.0722 * chan[2];
}

function contrastRatio(fg: [number, number, number], bg: [number, number, number]): number {
  const l1 = relLum(fg);
  const l2 = relLum(bg);
  const hi = Math.max(l1, l2);
  const lo = Math.min(l1, l2);
  return (hi + 0.05) / (lo + 0.05);
}

function resolveOpaqueBg(el: Element | null): [number, number, number] {
  let cur: Element | null = el;
  while (cur) {
    const cs = window.getComputedStyle(cur);
    const parsed = parseRgb(cs.backgroundColor);
    if (parsed && parsed[3] >= 0.92) {
      return [parsed[0], parsed[1], parsed[2]];
    }
    cur = cur.parentElement;
  }
  return [10, 10, 12];
}

function checkSingleCharOrphan(textNode: Text): { lines: number; lastLineChars: number; sample: string } | null {
  const raw = textNode.nodeValue || "";
  const indices: number[] = [];
  for (let i = 0; i < raw.length; i++) {
    if (!/\s/.test(raw[i])) {
      indices.push(i);
    }
  }
  if (indices.length < 4) return null;

  const range = document.createRange();
  const lineBuckets: number[][] = [];
  for (const idx of indices) {
    range.setStart(textNode, idx);
    range.setEnd(textNode, idx + 1);
    const r = range.getBoundingClientRect();
    if (r.width <= 0 || r.height <= 0) continue;
    const midY = r.top + r.height * 0.5;
    let placed = false;
    for (const b of lineBuckets) {
      if (Math.abs(b[0] - midY) < r.height * 0.55) {
        b.push(midY);
        placed = true;
        break;
      }
    }
    if (!placed) {
      lineBuckets.push([midY]);
    }
  }
  if (lineBuckets.length <= 1) return null;
  const lastCount = lineBuckets[lineBuckets.length - 1].length;
  return {
    lines: lineBuckets.length,
    lastLineChars: lastCount,
    sample: raw.trim().slice(0, 24),
  };
}

export const SafeZoneAudit: React.FC<AuditWrapperProps> = ({ g8Audit, children }) => {
  const frame = useCurrentFrame();
  const rootRef = React.useRef<HTMLDivElement | null>(null);

  useLayoutEffect(() => {
    if (!g8Audit || !rootRef.current) return;
    const handle = delayRender("g8-dom-telemetry");
    const timer = window.setTimeout(() => {
      try {
        const rootEl = rootRef.current!;
        const rootRect = rootEl.getBoundingClientRect();
        const sx = 1080 / Math.max(1, rootRect.width);
        const sy = 1920 / Math.max(1, rootRect.height);

        const critNodes = Array.from(rootEl.querySelectorAll('[data-safe-zone="critical"]'));
        const boxes = critNodes.map((node, idx) => {
          const r = node.getBoundingClientRect();
          return {
            index: idx,
            left: Math.round((r.left - rootRect.left) * sx * 10) / 10,
            top: Math.round((r.top - rootRect.top) * sy * 10) / 10,
            right: Math.round((r.right - rootRect.left) * sx * 10) / 10,
            bottom: Math.round((r.bottom - rootRect.top) * sy * 10) / 10,
            width: Math.round(r.width * sx * 10) / 10,
            height: Math.round(r.height * sy * 10) / 10,
          };
        });

        const textIssues: string[] = [];
        let minFontPx = 999;
        let minContrast = 999;

        for (const crit of critNodes) {
          const walker = document.createTreeWalker(crit, NodeFilter.SHOW_TEXT);
          let tNode = walker.nextNode() as Text | null;
          while (tNode) {
            const val = (tNode.nodeValue || "").trim();
            const parent = tNode.parentElement;
            if (val.length > 0 && parent) {
              const cs = window.getComputedStyle(parent);
              const op = Number(cs.opacity || "1");
              if (cs.display !== "none" && cs.visibility !== "hidden" && op >= 0.5) {
                const fpx = parseFloat(cs.fontSize || "0");
                if (fpx > 0 && fpx < minFontPx) minFontPx = fpx;
                if (fpx < 36) {
                  textIssues.push(`font_too_small(${fpx}px < 36px): ${val.slice(0, 18)}`);
                }
                const fg = parseRgb(cs.color);
                if (fg) {
                  const bg = resolveOpaqueBg(parent);
                  const cr = contrastRatio([fg[0], fg[1], fg[2]], bg);
                  if (cr < minContrast) minContrast = Math.round(cr * 100) / 100;
                  if (cr < 7.0) {
                    textIssues.push(`low_contrast(${cr.toFixed(2)} < 7.0): ${val.slice(0, 18)}`);
                  }
                }
                const orphan = checkSingleCharOrphan(tNode);
                if (orphan && orphan.lastLineChars < 2) {
                  textIssues.push(`single_char_orphan(lines=${orphan.lines}): ${orphan.sample}`);
                }
              }
            }
            tNode = walker.nextNode() as Text | null;
          }
        }

        const payload = {
          frame,
          boxes,
          minFontPx: minFontPx === 999 ? null : minFontPx,
          minContrast: minContrast === 999 ? null : minContrast,
          textIssues,
        };
        // eslint-disable-next-line no-console
        console.log("__G8_TELEMETRY__" + JSON.stringify(payload));
      } finally {
        continueRender(handle);
      }
    }, 30);

    return () => {
      window.clearTimeout(timer);
    };
  }, [g8Audit, frame]);

  return (
    <AbsoluteFill ref={rootRef}>
      {children}
    </AbsoluteFill>
  );
};
