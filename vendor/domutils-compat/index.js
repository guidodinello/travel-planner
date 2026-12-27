// domutils 4 dropped the isTag re-export that css-select 5 and cheerio-select 2 call.
// Why this exists and when to delete it: docs/tools.md, "Dependency overrides".
export * from "domutils-v4";
export { isTag } from "domhandler";
