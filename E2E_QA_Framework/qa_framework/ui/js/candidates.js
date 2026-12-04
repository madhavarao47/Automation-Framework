// Shared by the recorder (locator candidates) and the healer (fuzzy re-location).
// Idempotent: safe to evaluate many times in the same page.
(() => {
  if (window.__qa) return;

  const TEST_ID_ATTRS = ["data-testid", "data-test", "data-test-id", "data-qa", "data-cy"];
  const MAX_TEXT = 60;

  const norm = (s) => (s || "").replace(/\s+/g, " ").trim();
  const short = (s) => { const t = norm(s); return t.length > MAX_TEXT ? "" : t; };
  const attrQuote = (s) => `"${String(s).replace(/\\/g, "\\\\").replace(/"/g, '\\"')}"`;

  function testIdAttrs(cfg) {
    const primary = (cfg && cfg.testIdAttribute) || "data-testid";
    return [primary, ...TEST_ID_ATTRS.filter((a) => a !== primary)];
  }

  function roleOf(el) {
    const explicit = el.getAttribute("role");
    if (explicit) return explicit.split(" ")[0];
    const tag = el.tagName.toLowerCase();
    if (tag === "button") return "button";
    if (tag === "a" && el.hasAttribute("href")) return "link";
    if (tag === "textarea") return "textbox";
    if (tag === "select") return el.multiple ? "listbox" : "combobox";
    if (/^h[1-6]$/.test(tag)) return "heading";
    if (tag === "img" && el.getAttribute("alt")) return "img";
    if (tag === "input") {
      const type = (el.getAttribute("type") || "text").toLowerCase();
      if (["button", "submit", "reset", "image"].includes(type)) return "button";
      if (type === "checkbox") return "checkbox";
      if (type === "radio") return "radio";
      if (type === "search") return "searchbox";
      if (type === "number") return "spinbutton";
      if (["text", "email", "tel", "url"].includes(type)) return "textbox";
    }
    return null;
  }

  function labelText(el) {
    if (el.labels && el.labels.length) return short(el.labels[0].innerText);
    const wrapping = el.closest("label");
    return wrapping ? short(wrapping.innerText) : "";
  }

  function accessibleName(el) {
    const aria = el.getAttribute("aria-label");
    if (aria) return short(aria);
    const labelledBy = el.getAttribute("aria-labelledby");
    if (labelledBy) {
      const text = labelledBy.split(/\s+/).map((id) => document.getElementById(id))
        .filter(Boolean).map((n) => n.innerText).join(" ");
      if (short(text)) return short(text);
    }
    const tag = el.tagName.toLowerCase();
    if (tag === "input" || tag === "textarea" || tag === "select") {
      const type = (el.getAttribute("type") || "").toLowerCase();
      if (["button", "submit", "reset"].includes(type)) return short(el.value);
      return labelText(el) || short(el.getAttribute("title")) || short(el.getAttribute("placeholder"));
    }
    if (tag === "img") return short(el.getAttribute("alt"));
    return short(el.innerText || el.textContent);
  }

  function isStableId(id) {
    return /^[A-Za-z][\w-]*$/.test(id) && id.length <= 40 && !/\d{3,}/.test(id);
  }

  function cssPath(el) {
    const parts = [];
    let node = el;
    while (node && node.nodeType === 1 && node !== document.documentElement) {
      if (node.id && isStableId(node.id)) { parts.unshift(`#${CSS.escape(node.id)}`); break; }
      let part = node.tagName.toLowerCase();
      const parent = node.parentElement;
      if (parent) {
        const same = Array.from(parent.children).filter((c) => c.tagName === node.tagName);
        if (same.length > 1) part += `:nth-of-type(${same.indexOf(node) + 1})`;
      }
      parts.unshift(part);
      node = parent;
    }
    return parts.join(" > ");
  }

  function fingerprint(el, cfg) {
    const testIdAttr = testIdAttrs(cfg).find((a) => el.getAttribute(a));
    const tag = el.tagName.toLowerCase();
    const type = (el.getAttribute("type") || "").toLowerCase();
    // Never fingerprint field contents: they may be secrets or test data.
    const isField = ["input", "textarea", "select"].includes(tag);
    const buttonValue = tag === "input" && ["button", "submit", "reset"].includes(type) ? el.value : "";
    return {
      tag,
      id: el.id || "",
      testid: testIdAttr ? el.getAttribute(testIdAttr) : "",
      name: el.getAttribute("name") || "",
      type: el.getAttribute("type") || "",
      role: roleOf(el) || "",
      text: isField ? short(buttonValue) : short(el.innerText || el.textContent),
      label: labelText(el),
      placeholder: el.getAttribute("placeholder") || "",
      aria: el.getAttribute("aria-label") || "",
      href: el.getAttribute("href") || "",
      classes: Array.from(el.classList).slice(0, 8),
    };
  }

  function hasPseudoText(el) {
    const nodes = [el, ...Array.from(el.querySelectorAll("*")).slice(0, 50)];
    return nodes.some((n) => ["::before", "::after"].some((p) => {
      const content = getComputedStyle(n, p).content;
      return content && !["none", "normal", '""', "''"].includes(content);
    }));
  }

  // Priority (Skill.md 5.4): test id, role, label, placeholder, text, CSS (stable attrs), CSS path.
  function candidates(el, cfg) {
    const out = [];
    const add = (strategy, args) => {
      const key = `${strategy}|${JSON.stringify(args)}`;
      if (!out.some((c) => c.key === key)) out.push({ key, strategy, ...args });
    };
    const tag = el.tagName.toLowerCase();
    const primaryAttr = testIdAttrs(cfg)[0];
    const testIdValue = el.getAttribute(primaryAttr);
    if (testIdValue) add("testid", { value: testIdValue });
    const role = roleOf(el);
    const name = accessibleName(el);
    // Playwright adds ::before/::after text (icon fonts) to names from content; ours would not match.
    const nameFromContent = !el.getAttribute("aria-label") && !el.getAttribute("aria-labelledby")
      && !["input", "textarea", "select", "img"].includes(tag);
    if (role && name && !(nameFromContent && hasPseudoText(el))) add("role", { value: role, name });
    const label = labelText(el);
    if (label) add("label", { value: label });
    const placeholder = el.getAttribute("placeholder");
    if (placeholder) add("placeholder", { value: placeholder });
    const text = short(el.innerText);
    if (text && !["input", "textarea", "select"].includes(tag)) add("text", { value: text });
    for (const attr of testIdAttrs(cfg).slice(1)) {
      const value = el.getAttribute(attr);
      if (value) add("css", { value: `[${attr}=${attrQuote(value)}]` });
    }
    if (el.id && isStableId(el.id)) add("css", { value: `#${CSS.escape(el.id)}` });
    const nameAttr = el.getAttribute("name");
    if (nameAttr) add("css", { value: `${tag}[name=${attrQuote(nameAttr)}]` });
    // Strict mode fails on ambiguous locators: unique ones first, ambiguous ones pinned by nth,
    // the positional CSS path last.
    const unique = [], pinned = [];
    for (const { key, ...c } of out) {
      const matches = matching(c, primaryAttr);
      // An element missing from its own matches means the approximation disagreed: keep it.
      if (matches === null || !matches.includes(el) || matches.length === 1) unique.push(c);
      else if (c.strategy !== "css") pinned.push({ ...c, nth: matches.indexOf(el) });
    }
    const path = cssPath(el);
    const last = unique.some((c) => c.value === path) ? [] : [{ strategy: "css", value: path }];
    return [...unique, ...pinned, ...last];
  }

  // Approximates Playwright's matching (document order, hidden elements excluded where it does).
  const shown = (e) => !e.checkVisibility || e.checkVisibility({ visibilityProperty: true });
  const all = (sel) => Array.from(document.querySelectorAll(sel)).filter((e) => !e.closest("#__qa_toolbar_host"));
  function matching(c, testIdAttr) {
    try {
      if (c.strategy === "testid") return all(`[${testIdAttr}=${attrQuote(c.value)}]`);
      if (c.strategy === "css") return all(c.value);
      if (c.strategy === "role") {
        return all("*").filter((e) => roleOf(e) === c.value && accessibleName(e) === c.name
          && !e.closest("[aria-hidden=true]") && shown(e));
      }
      if (c.strategy === "placeholder") return all(`[placeholder=${attrQuote(c.value)}]`);
      if (c.strategy === "label") {
        return all("input, textarea, select, button, [aria-label]").filter(
          (e) => labelText(e) === c.value || norm(e.getAttribute("aria-label")) === c.value);
      }
      if (c.strategy === "text") {
        return all("body *").filter((e) => norm(e.textContent) === c.value
          && !Array.from(e.children).some((k) => norm(k.textContent) === c.value));
      }
    } catch (err) { /* invalid selector: keep the candidate, the healer will verify it */ }
    return null;
  }

  function describe(el, cfg) {
    const fp = fingerprint(el, cfg);
    const label = accessibleName(el) || fp.testid || fp.id || fp.name || fp.placeholder || fp.tag;
    return { name: label.slice(0, MAX_TEXT), candidates: candidates(el, cfg), fingerprint: fp };
  }

  // ---------------------------------------------------------------- healing
  const tokens = (s) => new Set(norm(s).toLowerCase().split(" ").filter(Boolean));
  function jaccard(a, b) {
    if (!a.size && !b.size) return 0;
    let inter = 0;
    a.forEach((x) => { if (b.has(x)) inter += 1; });
    return inter / (a.size + b.size - inter);
  }
  function textScore(expected, actual) {
    if (!expected) return 0;
    const e = norm(expected).toLowerCase(), a = norm(actual).toLowerCase();
    if (!a) return 0;
    if (e === a) return 1;
    const dice = bigramDice(e, a);
    if (a.includes(e) || e.includes(a)) return Math.max(0.7, dice);
    return Math.max(dice, jaccard(tokens(e), tokens(a)));
  }
  // Sorensen-Dice on character bigrams: "login-button" vs "login-btn" is about 0.7.
  function bigramDice(a, b) {
    if (a.length < 2 || b.length < 2) return a === b ? 1 : 0;
    const grams = (s) => { const m = new Map(); for (let i = 0; i < s.length - 1; i++) { const g = s.slice(i, i + 2); m.set(g, (m.get(g) || 0) + 1); } return m; };
    const ga = grams(a), gb = grams(b);
    let overlap = 0;
    ga.forEach((n, g) => { overlap += Math.min(n, gb.get(g) || 0); });
    return (2 * overlap) / (a.length - 1 + b.length - 1);
  }
  const FUZZY_KEYS = new Set(["testid", "id", "text", "name", "label", "placeholder", "aria", "href"]);
  function visible(el) {
    const rect = el.getBoundingClientRect();
    return rect.width > 0 && rect.height > 0 && getComputedStyle(el).visibility !== "hidden";
  }

  // Weighted similarity of each same-tag element against the recorded fingerprint.
  function findBest(fp, cfg) {
    const weights = { testid: 0.3, id: 0.2, text: 0.2, name: 0.1, label: 0.1, placeholder: 0.08, aria: 0.08, href: 0.05, type: 0.04, classes: 0.05 };
    const present = Object.keys(weights).filter((k) => (k === "classes" ? fp.classes && fp.classes.length : fp[k]));
    const possible = present.reduce((sum, k) => sum + weights[k], 0);
    if (!possible) return null;

    const scored = [];
    for (const el of Array.from(document.querySelectorAll(fp.tag)).slice(0, 3000)) {
      if (!visible(el) || el.closest("#__qa_toolbar_host")) continue;
      const cur = fingerprint(el, cfg);
      let score = 0;
      for (const key of present) {
        if (key === "classes") score += weights.classes * jaccard(new Set(fp.classes), new Set(cur.classes));
        else if (FUZZY_KEYS.has(key)) score += weights[key] * textScore(fp[key], cur[key]);
        else if (fp[key] === cur[key]) score += weights[key];
      }
      scored.push({ el, score: score / possible });
    }
    scored.sort((a, b) => b.score - a.score);
    if (!scored.length) return null;
    const [best, second] = scored;
    const margin = second ? best.score - second.score : best.score;
    const token = Math.random().toString(36).slice(2, 10);
    best.el.setAttribute("data-qa-heal", token);
    return {
      selector: `[data-qa-heal="${token}"]`,
      score: Math.round(best.score * 1000) / 1000,
      margin: Math.round(margin * 1000) / 1000,
      described: describe(best.el, cfg),
    };
  }

  window.__qa = { describe, candidates, fingerprint, findBest, accessibleName };
})();
