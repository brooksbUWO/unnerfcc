// node --test engine/apply-code-patches.test.mjs
// Regression: minified names may contain `$`. A replacement STRING passed to
// String.replace re-interprets `$2` as capture group 2, so the 2.1.258 guard
// `if(o==="max"&&!$2(n))o="high"` became `if(o==="max"&&!o(n))o="xhigh"` and the
// Skill tool crashed with `o is not a function ('o' is "max")` on any skill whose
// frontmatter says `effort: max`.
import { test } from "node:test";
import assert from "node:assert/strict";
import { applyCodePatches } from "./apply-code-patches.mjs";

const STOCK_2_1_258 =
  'function x(e,n){let o=e;if(typeof o==="string"&&jk(o))o=AU(o,n);' +
  'if(o==="max"&&!$2(n))o="high";if(o==="xhigh"&&!F2(n))o="high";return o}' +
  'function v(e){if(e==="low"||e==="medium"||e==="high"||e==="xhigh")return e;return"high"}';

test("cascade-max-fallback keeps a $-named capability guard intact", () => {
  const { js } = applyCodePatches(STOCK_2_1_258, {});
  assert.match(js, /if\(o==="max"&&!\$2\(n\)\)o="xhigh"/, "guard must still call $2, not the effort string");
  assert.doesNotMatch(js, /!o\(n\)/, "the effort variable must never be called as a function");
});

test("validator-accepts-max survives a $ in the captured parameter name", () => {
  const src = STOCK_2_1_258.replace(/\be==="low"\|\|e==="medium"\|\|e==="high"\|\|e==="xhigh"\)return e/,
    '$1==="low"||$1==="medium"||$1==="high"||$1==="xhigh")return $1');
  const { js } = applyCodePatches(src, {});
  assert.match(js, /\$1==="xhigh"\|\|\$1==="max"\)return/, "validator chain must name the captured param verbatim");
});

// Refusal retry: stock 2.1.321 retries a safety-classifier stop ONCE per turn. The gate
// reads a boolean "spent" guard; the turn loop sets it to !0 after the first retry.
const GATE_2_1_321 =
  'function M8o(e,n){try{return!n&&ns(e)!=="auxiliary"&&!i.CLAUDE_CODE_DISABLE_REFUSAL_RETRY}catch(s){return a(s),!1}}';
const SPENT_2_1_321 =
  'j={guards:{...Dt,refusalRetrySpent:!0,firstRefusalCyberVerification:{refusingModel:Ie,cyberVerification:x}}}';

test("refusal-retry gate allows retries while the count is under the ceiling", () => {
  const { js, results } = applyCodePatches(GATE_2_1_321, {});
  const r = results.find((x) => x.name === "refusal-retry-gate-counts");
  assert.equal(r.status, "applied", r.detail);
  assert.match(js, /return\(n\|0\)<\(\+process\.env\.CLAUDE_CODE_REFUSAL_RETRY_MAX\|\|5\)&&ns\(e\)!=="auxiliary"/);
  const gate = new Function("ns", "i", "a", "process", js + ";return M8o;");
  const env = { env: {} };
  const M8o = gate(() => "main", {}, () => {}, env);
  assert.equal(M8o("q", false), true, "a fresh turn retries");
  assert.equal(M8o("q", 4), true, "retry 5 of 5 is still allowed");
  assert.equal(M8o("q", 5), false, "the ceiling stops the sixth retry");
  env.env.CLAUDE_CODE_REFUSAL_RETRY_MAX = "2";
  assert.equal(M8o("q", 2), false, "the env ceiling applies");
});

test("refusal-retry spent flag becomes a counter of the guards object", () => {
  const { js, results } = applyCodePatches(SPENT_2_1_321, {});
  const r = results.find((x) => x.name === "refusal-retry-spent-counts");
  assert.equal(r.status, "applied", r.detail);
  assert.match(js, /refusalRetrySpent:\(Dt\.refusalRetrySpent\|0\)\+1,firstRefusalCyberVerification/);
});

test("refusal-retry patches are idempotent and keep a $-named guards object", () => {
  const src = SPENT_2_1_321.replace("...Dt,", "...$D,") + GATE_2_1_321;
  const once = applyCodePatches(src, {}).js;
  assert.match(once, /refusalRetrySpent:\(\$D\.refusalRetrySpent\|0\)\+1/);
  const twice = applyCodePatches(once, {});
  assert.equal(twice.js, once);
  for (const name of ["refusal-retry-gate-counts", "refusal-retry-spent-counts"]) {
    assert.equal(twice.results.find((x) => x.name === name).status, "already");
  }
});
