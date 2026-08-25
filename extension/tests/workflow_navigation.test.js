import assert from "node:assert/strict";
import fs from "node:fs";

const popup = fs.readFileSync(new URL("../popup/popup.js", import.meta.url), "utf8");
const sidepanel = fs.readFileSync(new URL("../sidepanel/sidepanel.js", import.meta.url), "utf8");

assert.match(popup, /\/ai-workbench\?pid=/);
assert.match(popup, /\/products\?highlight=/);
assert.match(sidepanel, /\/ai-workbench\?pid=/);
assert.match(sidepanel, /\/products\?highlight=/);
