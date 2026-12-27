// Capture the browser compositor. Repeat unchanged frames to retain real wall time.
import { spawn } from "node:child_process";
import { once } from "node:events";

export async function recordPage(page, file) {
  const fps = 20;
  const encoder = spawn(
    process.env.GEOMIND_FFMPEG || "ffmpeg",
    [
      "-hide_banner",
      "-loglevel",
      "error",
      "-nostdin",
      "-n",
      "-threads",
      "2",
      "-f",
      "image2pipe",
      "-framerate",
      String(fps),
      "-vcodec",
      "mjpeg",
      "-i",
      "pipe:0",
      "-an",
      "-c:v",
      "libx264",
      "-threads",
      "2",
      "-preset",
      "veryfast",
      "-crf",
      "16",
      "-pix_fmt",
      "yuv420p",
      "-movflags",
      "+faststart",
      "-metadata",
      "title=GeoMind AI | A fleet decision in New York",
      file,
    ],
    { windowsHide: true, stdio: ["pipe", "ignore", "inherit"] },
  );
  await once(encoder, "spawn");
  let error;
  encoder.stdin.on("error", (e) => {
    error = e;
  });
  const closed = once(encoder, "close");
  const cdp = await page.context().newCDPSession(page);
  let first,
    previous,
    count = 0;
  let pending = Promise.resolve();
  const add = (image, until) => {
    while (previous && count < until) {
      const frame = previous;
      pending = pending
        .then(async () => {
          if (!error && !encoder.stdin.write(frame)) await once(encoder.stdin, "drain");
        })
        .catch((e) => {
          error = e;
        });
      count++;
    }
    previous = image;
  };
  try {
    cdp.on("Page.screencastFrame", ({ data, sessionId, metadata }) => {
      cdp.send("Page.screencastFrameAck", { sessionId }).catch(() => {});
      if (!metadata.timestamp) return;
      first ??= metadata.timestamp;
      const to = Math.round((metadata.timestamp - first) * fps);
      if (to > fps * 180) {
        error = new Error("Demonstration exceeded three minutes");
        return;
      }
      add(Buffer.from(data, "base64"), to);
    });
    await cdp.send("Page.startScreencast", { format: "jpeg", quality: 96, everyNthFrame: 1 });
  } catch (e) {
    encoder.stdin.end();
    throw e;
  }
  return async () => {
    await cdp.send("Page.stopScreencast").catch(() => {});
    if (first)
      add(
        null,
        Math.min(fps * 180, Math.max(count + 1, Math.round((Date.now() / 1000 - first) * fps))),
      );
    await pending;
    encoder.stdin.end();
    const [status] = await closed;
    if (error) throw error;
    if (status !== 0 || count === 0)
      throw Error("Check the encoder and Chromium screencast support");
    return count / fps;
  };
}
