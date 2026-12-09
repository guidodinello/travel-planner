import fs from "node:fs";
import os from "node:os";
const tryRead = (p) => { try { fs.readFileSync(p); return "read"; } catch (e) { return e.code; } };
console.log("ssh:", tryRead(os.homedir() + "/.ssh/id_ed25519"));
console.log("aws:", tryRead(os.homedir() + "/.aws/credentials"));
console.log("env:", tryRead(".env"));
console.log("env keys:", Object.keys(process.env).join(","));
try { const r = await fetch("https://example.org/"); console.log("fetch:", r.status); } catch (e) { console.log("fetch failed:", e.cause?.code); }
