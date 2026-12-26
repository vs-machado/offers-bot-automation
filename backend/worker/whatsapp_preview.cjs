const fs = require("node:fs");
const { downloadContentFromMessage } = require(
  "/opt/whatsapp-media/node_modules/@adiwajshing/baileys",
);

async function main() {
  const [directPath, key] = JSON.parse(fs.readFileSync(0, "utf8"));
  if (!/^\/[a-zA-Z0-9_?=&.%+\/~:-]{1,1000}$/.test(directPath) || directPath.startsWith("//")) {
    throw new Error("Invalid preview path");
  }
  const mediaKey = Buffer.from(key, "base64");
  if (mediaKey.length !== 32) throw new Error("Invalid preview key");
  const stream = await downloadContentFromMessage({ directPath, mediaKey }, "thumbnail-link");
  const chunks = [];
  let size = 0;
  for await (const chunk of stream) {
    size += chunk.length;
    if (size > 8 * 1024 * 1024) throw new Error("Preview too large");
    chunks.push(chunk);
  }
  const image = Buffer.concat(chunks);
  if (image[0] !== 255 || image[1] !== 216 || image[2] !== 255) {
    throw new Error("Invalid JPEG");
  }
  process.stdout.write(image);
}

main().catch(() => { process.exitCode = 1; });
