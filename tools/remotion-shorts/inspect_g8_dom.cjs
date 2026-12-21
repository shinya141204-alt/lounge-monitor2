#!/usr/bin/env node
/**
 * inspect_g8_dom.cjs
 * Bundles the Remotion project once and renders specified keyframes in real headless Chromium
 * with `inputProps: { g8Audit: true }`, capturing live DOM bounding boxes, computed font sizes,
 * WCAG contrast ratios, 1-char orphan checks, and exact 1080x1920 reference PNG stills for ROI SSIM.
 */
const path = require("path");
const fs = require("fs");
const { bundle } = require("@remotion/bundler");
const { selectComposition, renderStill } = require("@remotion/renderer");

async function main() {
  const payloadArg = process.argv[2];
  if (!payloadArg) {
    throw new Error("Usage: node inspect_g8_dom.cjs '<json_jobs>'");
  }
  const jobs = JSON.parse(payloadArg);
  const entryPoint = path.resolve(__dirname, "src/index.ts");
  const serveUrl = await bundle({
    entryPoint,
    onProgress: () => {},
  });

  const results = {};
  for (const job of jobs) {
    const { compositionId, frames, outDir } = job;
    fs.mkdirSync(outDir, { recursive: true });
    const inputProps = { g8Audit: true };
    const composition = await selectComposition({
      serveUrl,
      id: compositionId,
      inputProps,
    });

    results[compositionId] = [];
    for (const frame of frames) {
      let telemetry = null;
      const pngPath = path.join(outDir, `${compositionId}_f${frame}.png`);
      await renderStill({
        composition,
        serveUrl,
        output: pngPath,
        frame,
        imageFormat: "png",
        inputProps,
        onBrowserLog: (log) => {
          const txt = String(log.text || "");
          const idx = txt.indexOf("__G8_TELEMETRY__");
          if (idx >= 0) {
            try {
              telemetry = JSON.parse(txt.slice(idx + "__G8_TELEMETRY__".length));
            } catch (_) {}
          }
        },
      });
      results[compositionId].push({
        frame,
        pngPath,
        telemetry,
      });
    }
  }

  process.stdout.write("__G8_BATCH_RESULT__" + JSON.stringify(results) + "\n");
}

main().catch((err) => {
  process.stderr.write(String(err && err.stack ? err.stack : err) + "\n");
  process.exit(1);
});
