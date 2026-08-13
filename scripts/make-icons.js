#!/usr/bin/env node
/*
 * Generates the TawfikTunnel app icon set (PNG + ICO + ICNS) with no external
 * dependencies. The logo is drawn procedurally at each target resolution, so
 * every size is crisp. Run with: node scripts/make-icons.js
 */
const fs = require("fs");
const path = require("path");
const zlib = require("zlib");

const OUT = path.join(__dirname, "..", "gui", "src-tauri", "icons");
const CORE_STATIC = path.join(
  __dirname,
  "..",
  "core",
  "tawfiktunnel",
  "static",
  "img"
);
fs.mkdirSync(OUT, { recursive: true });

// ---- CRC32 (for PNG chunks) --------------------------------------------
const CRC_TABLE = (() => {
  const t = new Uint32Array(256);
  for (let n = 0; n < 256; n++) {
    let c = n;
    for (let k = 0; k < 8; k++) c = c & 1 ? 0xedb88320 ^ (c >>> 1) : c >>> 1;
    t[n] = c >>> 0;
  }
  return t;
})();
function crc32(buf) {
  let c = 0xffffffff;
  for (let i = 0; i < buf.length; i++) c = CRC_TABLE[(c ^ buf[i]) & 0xff] ^ (c >>> 8);
  return (c ^ 0xffffffff) >>> 0;
}

// ---- Colours ------------------------------------------------------------
const TEAL = [20, 184, 166];
const INDIGO = [99, 102, 241];
function lerp(a, b, t) {
  return [
    Math.round(a[0] + (b[0] - a[0]) * t),
    Math.round(a[1] + (b[1] - a[1]) * t),
    Math.round(a[2] + (b[2] - a[2]) * t),
  ];
}

// Draw the logo into an RGBA buffer at the given size.
function render(size) {
  const buf = Buffer.alloc(size * size * 4);
  const r = 0.185; // corner radius (normalised)
  for (let y = 0; y < size; y++) {
    const ny = (y + 0.5) / size;
    for (let x = 0; x < size; x++) {
      const nx = (x + 0.5) / size;
      const i = (y * size + x) * 4;

      // rounded-square alpha mask
      let alpha = 255;
      const cx = Math.min(nx, 1 - nx);
      const cy = Math.min(ny, 1 - ny);
      if (cx < r && cy < r) {
        const dx = r - cx;
        const dy = r - cy;
        const d = Math.sqrt(dx * dx + dy * dy);
        if (d > r) alpha = 0;
        else if (d > r - 0.01) alpha = Math.round(255 * (r - d) / 0.01);
      }

      // background gradient
      let [rr, gg, bb] = lerp(TEAL, INDIGO, ny);

      // white "T"
      const inBar = nx >= 0.22 && nx <= 0.78 && ny >= 0.235 && ny <= 0.355;
      const inStem = nx >= 0.44 && nx <= 0.56 && ny >= 0.235 && ny <= 0.745;
      if (inBar || inStem) {
        rr = gg = bb = 255;
      }

      buf[i] = rr;
      buf[i + 1] = gg;
      buf[i + 2] = bb;
      buf[i + 3] = alpha;
    }
  }
  return buf;
}

// ---- PNG encoder --------------------------------------------------------
function chunk(type, data) {
  const len = Buffer.alloc(4);
  len.writeUInt32BE(data.length, 0);
  const typeBuf = Buffer.from(type, "ascii");
  const crc = Buffer.alloc(4);
  crc.writeUInt32BE(crc32(Buffer.concat([typeBuf, data])), 0);
  return Buffer.concat([len, typeBuf, data, crc]);
}
function encodePng(size) {
  const rgba = render(size);
  const sig = Buffer.from([137, 80, 78, 71, 13, 10, 26, 10]);
  const ihdr = Buffer.alloc(13);
  ihdr.writeUInt32BE(size, 0);
  ihdr.writeUInt32BE(size, 4);
  ihdr[8] = 8; // bit depth
  ihdr[9] = 6; // colour type RGBA
  ihdr[10] = 0;
  ihdr[11] = 0;
  ihdr[12] = 0;
  // raw scanlines with filter byte 0
  const raw = Buffer.alloc(size * (size * 4 + 1));
  for (let y = 0; y < size; y++) {
    raw[y * (size * 4 + 1)] = 0;
    rgba.copy(raw, y * (size * 4 + 1) + 1, y * size * 4, (y + 1) * size * 4);
  }
  const idat = zlib.deflateSync(raw, { level: 9 });
  return Buffer.concat([
    sig,
    chunk("IHDR", ihdr),
    chunk("IDAT", idat),
    chunk("IEND", Buffer.alloc(0)),
  ]);
}

// ---- ICO (Windows) — wraps a 256px PNG ---------------------------------
function encodeIco(png256) {
  const header = Buffer.alloc(6);
  header.writeUInt16LE(0, 0);
  header.writeUInt16LE(1, 2); // type: icon
  header.writeUInt16LE(1, 4); // count
  const entry = Buffer.alloc(16);
  entry[0] = 0; // width 256 -> 0
  entry[1] = 0; // height 256 -> 0
  entry[2] = 0;
  entry[3] = 0;
  entry.writeUInt16LE(1, 4); // planes
  entry.writeUInt16LE(32, 6); // bpp
  entry.writeUInt32LE(png256.length, 8);
  entry.writeUInt32LE(22, 12); // offset = 6 + 16
  return Buffer.concat([header, entry, png256]);
}

// ---- ICNS (macOS) — wraps PNGs -----------------------------------------
function icnsChunk(type, png) {
  const head = Buffer.alloc(8);
  Buffer.from(type, "ascii").copy(head, 0);
  head.writeUInt32BE(png.length + 8, 4);
  return Buffer.concat([head, png]);
}
function encodeIcns(map) {
  const chunks = [
    icnsChunk("ic07", map[128]),
    icnsChunk("ic08", map[256]),
    icnsChunk("ic09", map[512]),
  ];
  const body = Buffer.concat(chunks);
  const head = Buffer.alloc(8);
  Buffer.from("icns", "ascii").copy(head, 0);
  head.writeUInt32BE(body.length + 8, 4);
  return Buffer.concat([head, body]);
}

// ---- Generate -----------------------------------------------------------
const png = {};
for (const s of [32, 64, 128, 256, 512, 1024]) png[s] = encodePng(s);

fs.writeFileSync(path.join(OUT, "32x32.png"), png[32]);
fs.writeFileSync(path.join(OUT, "128x128.png"), png[128]);
fs.writeFileSync(path.join(OUT, "128x128@2x.png"), png[256]);
fs.writeFileSync(path.join(OUT, "icon.png"), png[512]);
fs.writeFileSync(path.join(OUT, "icon.ico"), encodeIco(png[256]));
fs.writeFileSync(path.join(OUT, "icon.icns"), encodeIcns(png));

// Windows Store style extras that Tauri references by default (optional but
// harmless to provide).
fs.writeFileSync(path.join(OUT, "Square30x30Logo.png"), encodePng(30));
fs.writeFileSync(path.join(OUT, "Square44x44Logo.png"), encodePng(44));
fs.writeFileSync(path.join(OUT, "Square71x71Logo.png"), encodePng(71));
fs.writeFileSync(path.join(OUT, "Square89x89Logo.png"), encodePng(89));
fs.writeFileSync(path.join(OUT, "Square107x107Logo.png"), encodePng(107));
fs.writeFileSync(path.join(OUT, "Square142x142Logo.png"), encodePng(142));
fs.writeFileSync(path.join(OUT, "Square150x150Logo.png"), encodePng(150));
fs.writeFileSync(path.join(OUT, "Square284x284Logo.png"), encodePng(284));
fs.writeFileSync(path.join(OUT, "Square310x310Logo.png"), encodePng(310));
fs.writeFileSync(path.join(OUT, "StoreLogo.png"), encodePng(50));

// Refresh the introspection dashboard logo too.
try {
  fs.mkdirSync(CORE_STATIC, { recursive: true });
  fs.writeFileSync(path.join(CORE_STATIC, "logo.png"), png[128]);
} catch (e) {
  /* non-fatal */
}

console.log("Icons written to", OUT);
