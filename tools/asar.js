// List and extract files from an Electron asar archive.
// asar layout: u32(4) | u32(pickle payload size) | u32(json length) | json | data
const fs = require("fs");
const path = require("path");

const ASAR = process.argv[2];
const OUT = process.argv[3];

const buf = fs.readFileSync(ASAR);
const jsonLen = buf.readUInt32LE(12);
const json = JSON.parse(buf.slice(16, 16 + jsonLen).toString("utf8"));
const dataStart = 8 + buf.readUInt32LE(4);

const got = [];
(function walk(node, prefix) {
  for (const [name, e] of Object.entries(node.files || {})) {
    const p = prefix ? prefix + "/" + name : name;
    if (e.files) walk(e, p);
    else if (e.offset !== undefined) {
      const sz = Number(e.size);
      got.push({ p, off: dataStart + Number(e.offset), sz });
    }
  }
})(json, "");

console.log("total files: " + got.length + "  dataStart=" + dataStart);
console.log("header json length: " + jsonLen);

if (process.argv[4] === "list") {
  const want = process.argv[5] || "";
  for (const f of got) if (f.p.includes(want)) console.log("  " + f.sz.toString().padStart(9) + "  " + f.p);
} else if (process.argv[4] === "dump") {
  const want = process.argv[5];
  const f = got.find((x) => x.p === want);
  if (!f) { console.error("not found: " + want); process.exit(1); }
  fs.mkdirSync(path.dirname(OUT), { recursive: true });
  fs.writeFileSync(OUT, buf.slice(f.off, f.off + f.sz));
  console.log("wrote " + f.sz + " B -> " + OUT);
}
