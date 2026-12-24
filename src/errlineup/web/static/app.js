"use strict";
// Text from scanned code only ever reaches the page through textContent, so it can't become markup.

const LETTERS = ["A", "B", "C", "D"];
const view = document.getElementById("view");
let results = null;
let question = null;
let chosenHeight = null;
let visit = 0;
const seen = new Set();

// A reply may arrive after the person has moved on. Then it must not replace what they are looking at.
function stillHere() {
  const then = visit;
  return () => then === visit;
}

function el(tag, props = {}, ...children) {
  const node = document.createElement(tag);
  for (const [key, value] of Object.entries(props)) {
    if (key.startsWith("on")) node.addEventListener(key.slice(2), value);
    else if (key === "class") node.className = value;
    else if (value === true) node.setAttribute(key, "");
    else if (value !== false && value != null) node.setAttribute(key, value);
  }
  node.append(...children.flat(Infinity).filter((c) => c != null && c !== false));
  return node;
}

// `code` parts of a card become <code>. Everything stays text.
function prose(text) {
  return text.split(/(`[^`]*`)/).filter(Boolean).map((part) =>
    part.length > 1 && part.startsWith("`") && part.endsWith("`") ? el("code", {}, part.slice(1, -1)) : part);
}

const count = (n, one, many = one + "s") => `${n} ${n === 1 ? one : many}`;

async function call(path, body) {
  const options = body === undefined ? {} : {
    method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body),
  };
  let reply;
  try {
    reply = await fetch(path, options);
  } catch {
    throw new Error("The dashboard isn't answering. Is `errlineup serve` still running?");
  }
  const data = await reply.json();
  if (!reply.ok) throw new Error(data.error);
  return data;
}

function show(...nodes) {
  view.replaceChildren(...nodes.flat().filter(Boolean));
}

function trouble(error, retry) {
  show(el("div", { class: "paper" }, el("h1", {}, "That didn't work"), el("p", { class: "lead" }, prose(error.message)),
    el("div", { class: "tools" }, el("button", { class: "plain", onclick: retry }, "Try again"))));
}

// Results

function headline(r) {
  const t = r.trial;
  if (!r.messages) return ["No error messages found", "Nothing in this folder raises or logs an error."];
  if (!t) {
    return [`No model has judged these ${count(r.messages, "message")} yet`,
      "Run `errlineup lineup --model qwen3:4b` with any model you have in Ollama, or take the stand yourself."];
  }
  if (!t.qualified) {
    return [`${modelName(t)} can't judge these messages`,
      `It solved ${t.controls.correct} of ${t.controls.total} control lineups and needs ${t.controls.needed}. ` +
      "Its answers would be guesses, so it wasn't asked about your code. Try a larger model."];
  }
  if (!t.verdicts.length) {
    return ["No message could be judged", "The reasons are listed below."];
  }
  const poor = t.verdicts.filter((v) => !v.clear).length;
  const all = t.verdicts.length;
  const title = poor === 0 ? `All ${count(all, "judged message")} can be understood`
    : `${poor} of ${count(all, "message")} ${poor === 1 ? "doesn't" : "don't"} say what went wrong`;
  const stale = t.outdated ? ` ${count(t.outdated, "message has", "messages have")} changed since, so run it again.` : "";
  return [title, `${modelName(t)} saw each message four times and picked its cause out of four. ` +
    `Three right picks make a message clear.${stale}`];
}

const modelName = (t) => t.witness.replace(/^(ollama|openai):/, "").replace(/@.*$/, "").replace(/:latest$/, "");

// Five people against a height chart. Height is the number of right picks, the board is how many messages got there.
const height = (hits) => 29 + hits * 16;

function chart(t) {
  const people = [0, 1, 2, 3, 4].map((hits) => {
    const n = t.verdicts.filter((v) => v.hits === hits).length;
    const person = el("span", { class: "person" }, el("span", { class: "board" }, String(n)));
    person.style.height = `${height(hits)}%`;
    return el("button", {
      type: "button", disabled: n === 0, "aria-pressed": String(chosenHeight === hits),
      class: `suspect${hits >= 3 ? " clear" : ""}${n ? "" : " nobody"}`,
      "aria-label": `${count(n, "message")} picked right ${hits} of 4 times. Show only these.`,
      onclick: () => {
        chosenHeight = chosenHeight === hits ? null : hits;
        renderResults();
        view.querySelectorAll(".suspect")[hits].focus({ preventScroll: true });
      },
    }, person);
  });
  const marks = [4, 3, 2, 1, 0].map((hits) => {
    const mark = el("div", { class: `mark${hits === 3 ? " pass" : ""}`, "aria-hidden": "true" },
      el("span", {}, String(hits)), el("span", {}, String(hits)));
    mark.style.bottom = `${height(hits)}%`;
    return mark;
  });
  return el("div", { class: "chart", role: "group", "aria-label": "Messages by number of right picks" }, marks, people);
}

function facts(pairs) {
  return el("dl", { class: "facts" }, pairs.filter(Boolean).map(([term, value]) =>
    [el("dt", {}, term), el("dd", {}, typeof value === "string" ? prose(value) : value)]));
}

function verdictEntry(v) {
  return el("li", {}, el("p", { class: "said" }, v.site.statement), el("p", { class: "where" }, v.site.where), facts([
    ["Right picks", `${v.hits} of 4`],
    ["Real cause", v.site.card],
    v.confused_with && ["Taken for", v.confused_with.card],
  ]));
}

function findingEntry(f) {
  const many = f.sites.length > 1;
  return el("li", {}, el("p", { class: "said" }, f.sites[0].statement),
    many ? null : el("p", { class: "where" }, f.sites[0].where), facts([
      ["Problem", f.detail],
      ["Fix", f.advice],
      many ? ["Shown by", f.sites.map((s) => el("p", { class: "source" }, prose(s.card), el("br"),
        el("span", { class: "where" }, s.where)))] : ["Cause", f.sites[0].card],
    ]));
}

function section(title, note, entries) {
  return el("section", {}, el("h2", {}, title), note && el("p", { class: "note" }, prose(note)),
    el("ul", { class: "entries" }, entries));
}

function fold(title, note, entries) {
  return el("details", {}, el("summary", {}, title), note && el("p", { class: "note" }, note),
    el("ul", { class: "entries" }, entries));
}

function renderResults() {
  const r = results;
  const t = r.trial && r.trial.qualified && r.trial.verdicts.length ? r.trial : null;
  const [title, lead] = headline(r);
  const must = r.findings.filter((f) => f.fails);
  const more = r.findings.filter((f) => !f.fails);
  const parts = [];

  if (t) {
    const picked = chosenHeight === null ? t.verdicts.filter((v) => !v.clear)
      : t.verdicts.filter((v) => v.hits === chosenHeight);
    const sorted = [...picked].sort((a, b) => a.hits - b.hits || a.site.where.localeCompare(b.site.where));
    if (sorted.length) {
      parts.push(section(
        chosenHeight === null ? "Messages a reader can't place" : `Picked right ${chosenHeight} of 4 times`,
        chosenHeight === null ? "This is the model's opinion. A small model can stumble over a good message, and a good "
          + "model still guesses some vague ones right." : null,
        sorted.map(verdictEntry)));
    }
  }
  if (must.length) {
    parts.push(section("Found by reading the code", "No model needed. `errlineup scan` fails on these.",
      must.map(findingEntry)));
  }
  const folds = [];
  if (more.length) {
    folds.push(fold(`${count(more.length, "message")} could say more`,
      "The code compares a value that the message leaves out.", more.map(findingEntry)));
  }
  if (r.trial && r.trial.unjudged.length) {
    folds.push(fold(`${count(r.trial.unjudged.length, "message")} not judged`, null, r.trial.unjudged.map((u) =>
      el("li", {}, el("p", { class: "said" }, u.site.statement), el("p", { class: "where" }, u.site.where),
        el("p", {}, `Not judged because ${u.reason}.`)))));
  }
  if (r.problems.length) {
    folds.push(fold(`${count(r.problems.length, "file")} skipped`, null, r.problems.map((p) =>
      el("li", {}, el("p", { class: "said" }, p.path), el("p", {}, `Line ${p.line}: ${p.reason}`)))));
  }
  if (folds.length) parts.push(el("section", {}, folds));
  if (!parts.length && r.messages) parts.push(el("section", {}, el("p", {}, "Reading the code turned up nothing to fix.")));

  show(
    el("div", { class: "wall" }, el("h1", {}, title), el("p", { class: "lead" }, prose(lead)), t && chart(t)),
    el("p", { class: "dado" }, t ? "Height: how often the model picked the right cause. Board: how many messages."
      : `${count(r.messages, "error message")} in ${count(r.files, "file")}`),
    el("div", { class: "paper" }, parts, el("div", { class: "tools" },
      el("button", { class: "plain", type: "button", onclick: rescan }, "Read the code again"))),
  );
}

async function rescan(event) {
  const here = stillHere();
  event.target.disabled = true;
  event.target.textContent = "Reading the code";
  try {
    results = await call("/api/rescan", {});
    if (here()) renderResults();
  } catch (error) {
    if (here()) trouble(error, open);
  }
}

// Taking the stand

function scoreLine(you) {
  if (!you.played) return "Your score starts with the first answer.";
  const mine = `You: ${you.right} of ${you.played}.`;
  if (!you.shared) return mine;
  if (you.shared === you.played) return `${mine} The model on the same messages: about ${you.model_shared} of ${you.shared}.`;
  return `${mine} On the ${you.shared} the model has judged too, you got ${you.right_shared} and it gets about ${you.model_shared}.`;
}

function renderStand(outcome) {
  const q = question;
  const boards = q.cards.map((card, i) => {
    const letter = LETTERS[i];
    const isAnswer = outcome && outcome.answer === letter;
    const isPick = outcome && outcome.choice === letter;
    const verdict = isAnswer ? (isPick ? "Your pick, and the real cause" : "The real cause") : isPick ? "Your pick" : null;
    return el("li", {}, el("button", {
      type: "button", disabled: Boolean(outcome), class: isAnswer ? "true" : isPick ? "picked" : "",
      onclick: () => choose(letter), "aria-keyshortcuts": letter.toLowerCase(),
    },
      el("span", { class: "letter" }, letter),
      el("span", {}, prose(card)),
      outcome && el("span", { class: "reveal" }, verdict && el("strong", {}, verdict),
        el("span", { class: "where" }, outcome.places[i]))));
  });
  const next = el("button", { class: "next", type: "button", onclick: nextQuestion }, "Next message");
  show(
    el("div", { class: "stand" },
      el("p", { class: "lead" }, "You're on call and this message is all you get. Which situation caused it?"),
      el("h1", { class: `statement${q.statement.length > 110 ? " long" : ""}` }, q.statement),
      el("ol", { class: "boards" }, boards)),
    el("div", { class: "dado outcome", role: "status" },
      el("div", {}, outcome && el("strong", {}, outcome.right ? "Right." : `No, it was ${outcome.answer}.`),
        scoreLine(outcome ? outcome.you : results.you)),
      outcome && next),
    el("div", { class: "paper" }, el("p", { class: "note" }, outcome
      ? ["If you had to guess, the message is the problem.", el("span", { class: "keys" }, " Press Enter for the next one.")]
      : ["Values filled in at run time are shown as <value>.", el("span", { class: "keys" }, " Press A, B, C or D to answer.")])),
  );
  if (outcome) next.focus({ preventScroll: true });
}

async function choose(letter) {
  if (!question || question.done) return;
  const here = stillHere();
  question.done = true;
  try {
    const outcome = await call("/api/answer", { id: question.id, choice: letter });
    seen.add(outcome.message);
    results.you = outcome.you;
    if (here()) renderStand({ ...outcome, choice: letter });
  } catch (error) {
    if (here()) trouble(error, nextQuestion);
  }
}

async function nextQuestion() {
  const here = stillHere();
  try {
    const fresh = await call(`/api/lineup?seen=${encodeURIComponent([...seen].join(","))}`);
    if (!here()) return;
    question = fresh;
    if (question.id === null) {
      question = null;
      show(el("div", { class: "wall" }, el("h1", {}, "Not enough errors for a lineup"),
        el("p", { class: "lead" }, "A lineup needs at least four errors with different causes.")),
      el("p", { class: "dado" }, "Point errlineup at a larger project to play."));
      return;
    }
    if (question.left <= 1) seen.clear();
    renderStand(null);
  } catch (error) {
    if (here()) trouble(error, nextQuestion);
  }
}

document.addEventListener("keydown", (event) => {
  if (event.ctrlKey || event.metaKey || event.altKey || location.hash !== "#stand") return;
  const letter = event.key.toUpperCase();
  if (LETTERS.includes(letter)) choose(letter);
});

// Start

async function open() {
  visit += 1;
  const here = stillHere();
  const stand = location.hash === "#stand";
  document.getElementById("to-results").toggleAttribute("aria-current", !stand);
  document.getElementById("to-stand").toggleAttribute("aria-current", stand);
  try {
    const fresh = await call("/api/results");
    if (!here()) return;
    results = fresh;
    document.getElementById("project").textContent = results.project;
    document.title = `${results.project} · errlineup`;
    if (stand) await nextQuestion();
    else renderResults();
  } catch (error) {
    if (here()) trouble(error, open);
  }
}

window.addEventListener("hashchange", () => { open(); view.focus({ preventScroll: true }); window.scrollTo(0, 0); });
open();
