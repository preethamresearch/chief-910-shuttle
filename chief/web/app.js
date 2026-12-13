/* Chief · the 9:10 shuttle — demo platform.
   The whole morning is decided up front by /api/film, then played back as
   a clock. Every frame on screen is a real answer from the same engine
   that writes the graded file — nothing here is animation over a script. */

const $ = (id) => document.getElementById(id);

const state = {
  desk: null,
  scenarios: [],
  current: null,     // the chosen scenario
  film: null,        // frames + events for that scenario
  at: 0,             // index into film.frames
  timer: null,
  playing: false,
};

const AT_GATE_4 = "I’m at Gate 4. Where should I go?";

/* The constraint to surface at each moment. Chosen by what the frame
   actually shows, so it stays true if the data changes underneath. */
function ruleFor(frame, previous) {
  if (!frame) return null;
  if (frame.status === "hold") {
    return {
      title: "Two records must agree",
      body: "The approved transport sheet has moved, but no boarding-staff " +
            "confirmation is readable at this minute. One record never " +
            "authorises a four-minute walk, so Chief withholds the gate " +
            "rather than guessing.",
    };
  }
  if (previous && previous.note && !frame.note) {
    return {
      title: "A withdrawal takes effect in its own minute",
      body: "The rider asked to forget this note at exactly this minute. " +
            "It is now absent from the answer, the explanation and the " +
            "trace — and Chief does not even report that something was " +
            "withheld, because saying so would leak that it existed.",
    };
  }
  if (previous && previous.gate !== frame.gate && frame.gate !== null) {
    return {
      title: "Both records now name the same gate",
      body: "The confirmation has landed and matches the sheet. Only now " +
            "is Chief willing to move somebody.",
    };
  }
  if (previous && previous.route !== frame.route && previous.route) {
    return {
      title: "A boarding pass counts only once it has arrived",
      body: "A replacement pass has been received, and it is for a " +
            "different bus. A pass that was sent earlier but landed later " +
            "does not count until the minute it lands.",
    };
  }
  return {
    title: "Read only what had arrived",
    body: "Every record is filtered by the clock before it is ranked. " +
          "Anything posted later — however high its revision number — " +
          "has no effect yet.",
  };
}

/* ───────────────────────── boot ───────────────────────── */

async function boot() {
  state.desk = await (await fetch("/api/desk")).json();
  $("brand-sub").textContent =
    `Tamarind Works · ${state.desk.counts.staff.toLocaleString()} employees`;

  const got = await (await fetch("/api/scenarios")).json();
  state.scenarios = got.scenarios;
  drawScenarios();
  drawChoices();
  transport(false);
  drawDesk();
  wire();

  if (!state.scenarios.some((one) => one.login)) {
    flash("No scenario rider is present in this dataset.");
  }
}

function drawChoices() {
  const host = $("choices");
  host.innerHTML = "";
  state.scenarios.forEach((one, index) => {
    const button = document.createElement("button");
    button.className = "choice";
    button.type = "button";
    button.disabled = !one.login;
    button.innerHTML = `
      <span class="n">${index + 1}</span>
      <span>
        <b>${esc(one.title)}</b>
        <span>${esc(one.sub)}</span>
        ${one.login ? `<em>${esc(one.risk)}</em>`
                    : `<em>Not in this dataset — restart with --size 10000</em>`}
      </span>`;
    button.onclick = () => choose(one);
    host.append(button);
  });
}

function drawScenarios() {
  const bar = $("scenarios");
  bar.innerHTML = "";
  for (const one of state.scenarios) {
    const button = document.createElement("button");
    button.className = "scn";
    button.type = "button";
    button.disabled = !one.login;
    button.setAttribute("aria-pressed", "false");
    button.innerHTML = `<b>${esc(one.title)}</b><span>${esc(
      one.login ? one.sub : "not in this dataset — try --size 10000")}</span>`;
    button.onclick = () => choose(one);
    button.dataset.key = one.key;
    bar.append(button);
  }
}

/* ───────────────────────── scenario ───────────────────────── */

async function choose(scenario) {
  pause();
  state.current = scenario;
  $("chooser").hidden = true;
  $("device").classList.add("booting");
  clearStream();
  emit("lookup", scenario.from || "08:40", `Case loaded — ${scenario.title}`,
       scenario.risk);
  for (const button of document.querySelectorAll(".scn")) {
    button.setAttribute("aria-pressed", String(button.dataset.key === scenario.key));
  }

  const asks = asksFrom(scenario);
  $("question").textContent = asks;
  const query = new URLSearchParams({
    org: "TW", login: scenario.login, text: asks,
    from: scenario.from || "08:40", to: scenario.to || "09:03",
  });
  state.film = await (await fetch("/api/film?" + query)).json();
  state.at = 0;

  // Which bus is this rider actually on? Needed so the live-change panel
  // targets their trip rather than a hardcoded one.
  const riding = [...state.film.frames].reverse()
    .find((frame) => (frame.groups.passage || {}).trip);
  state.standingAt = Number((scenario.where || "Gate 4").replace(/\D/g, "")) || 4;
  state.farGate = null;
  state.trip = riding ? riding.groups.passage.trip : null;
  state.route = riding ? riding.route : null;
  drawSim();
  transport(true);

  $("scrub").max = String(state.film.frames.length - 1);
  $("scrub").value = "0";
  drawMarks();
  paint(0, { rewind: true, quiet: true });

  // the device "boots" for this rider, then waits to be started
  setTimeout(() => $("device").classList.remove("booting"), 60);
  const chain = state.film.frames[0].chain || [];
  emit("lookup", state.film.frames[0].clock, "Lookups walked for this rider",
       "Nobody types any of this — each step's answer is the next step's key.",
       `<ul class="ev-rows">${chain.map((step) =>
         `<li><span>${esc(step.index)} ${esc(step.key)}</span>` +
         `<b class="ok">${step.rows}</b></li>`).join("")}</ul>`);
  setNow(state.film.frames[0]);
  beReady(scenario);

}

function drawMarks() {
  const marks = $("scrub-marks");
  const frames = state.film.frames;
  const watch = new Set(state.current.watch || []);
  marks.innerHTML = "";
  frames.forEach((frame, index) => {
    const interesting = watch.has(frame.minute);
    if (!interesting && index !== 0 && index !== frames.length - 1
        && frame.minute % 5 !== 0) return;
    const tick = document.createElement("span");
    tick.textContent = clockLabel(frame.clock);
    tick.style.left = `${(index / Math.max(1, frames.length - 1)) * 100}%`;
    if (interesting) tick.className = "key";
    marks.append(tick);
  });
}

/* ───────────────────────── transport ───────────────────────── */

function play() {
  if (!state.film) {
    flash("Nothing is loaded to play — pick a scenario first.");
    return;
  }
  if (state.at >= state.film.frames.length - 1) {
    state.at = 0;
    $("feed").innerHTML = "";
  }
  state.playing = true;
  $("play").classList.remove("ready");
  $("ready-hint").hidden = true;
  // The Play button goes away for the whole journey, replaced by a live
  // progress chip. A button that sits there mid-run only invites a second
  // click, and if anything stalls it looks like the button is broken.
  $("play").hidden = true;
  $("running").hidden = false;
  showProgress();
  tick();
}

function tick() {
  clearTimeout(state.timer);
  state.timer = setTimeout(() => {
    if (!state.playing) return;
    if (state.at >= state.film.frames.length - 1) { finish(); return; }
    paint(state.at + 1);
    showProgress();
    tick();
  }, Number($("speed").value));
}

function showProgress() {
  if (!state.film) return;
  const total = state.film.frames.length;
  $("run-step").textContent = `${state.at + 1} / ${total}`;
  $("run-fill").style.width = `${((state.at + 1) / total) * 100}%`;
}

/* Stop, whatever the reason: reached the end, user hit restart, or a frame
   threw. Always restores the button so the demo can never dead-end. */
function pause() {
  state.playing = false;
  clearTimeout(state.timer);
  $("running").hidden = true;
  $("play").hidden = false;
  $("live-dot").hidden = true;
  const atEnd = state.film && state.at >= state.film.frames.length - 1;
  $("play-label").textContent = atEnd ? "Replay the morning" : "Play the morning";
}

function finish() {
  pause();
  $("play-label").textContent = "Replay the morning";
  tellOutcome();
}

/* ───────────────────────── paint one minute ───────────────────────── */

/* One bad frame must not strand the run. Wrap the real painter so a thrown
   error stops playback cleanly, restores the button and says what broke —
   instead of leaving a dead Play button and a frozen clock. */
function paint(index, options = {}) {
  try {
    render(index, options);
  } catch (problem) {
    console.error(problem);
    pause();
    flash(`Stopped at minute ${index + 1}: ${problem.message}`);
  }
}

function render(index, options = {}) {
  const frames = state.film.frames;
  const previous = index > 0 ? frames[index - 1] : null;
  const frame = frames[index];
  state.at = index;
  $("scrub").value = String(index);

  // clock, on the wall and on the device
  $("clock-now").textContent = clockLabel(frame.clock);
  $("clock-am").textContent = Number(frame.clock.slice(0, 2)) < 12 ? "am" : "pm";
  $("dev-clock").textContent = clockLabel(frame.clock);
  $("asked").textContent = `asked ${clockLabel(frame.clock)} am`;
  $("live-dot").hidden = !state.playing;

  // The screen should visibly react when the answer changes, the way a
  // real app would — not just swap text silently.
  const moved = previous && (previous.status !== frame.status
    || previous.gate !== frame.gate || previous.route !== frame.route);
  if (moved) {
    replay($("answer"), "is-new");
    tapAt(150, 300);
    notify(frame, previous);
  }
  if (previous && previous.note && !frame.note) {
    replay($("note"), "is-going");
    notify(frame, previous, "Your saved note was removed at your request.");
  }

  // rider
  $("rider-name").textContent = frame.name || "Not signed in";
  $("rider-login").textContent = state.current.login;
  $("avatar").textContent = (frame.name || "?").split(" ")
    .map((part) => part[0]).slice(0, 2).join("");

  // answer
  const label = { board: "Board", hold: "Checking",
                  cancelled: "Cancelled", unknown: "Not confirmed" };
  $("pill").textContent = label[frame.status] || frame.status;
  $("pill").className = "pill " + frame.status;
  $("headline").textContent = frame.headline;
  $("lines").innerHTML = (frame.lines || [])
    .map((line) => `<span>${esc(line)}</span>`).join("");

  // No ticket means no bus to show — either Chief could not confirm who is
  // signed in, or no pass has reached them yet. Say which, rather than
  // leaving an empty card.
  const showTicket = frame.route !== null;
  $("ticket").hidden = !showTicket;
  if (showTicket) {
    $("ticket").classList.toggle("is-held", frame.gate === null);
    const shown = frame.gate === null ? "—" : String(frame.gate);
    if ($("t-gate").textContent !== shown) replay($("t-gate"), "flip");
    $("t-gate").textContent = shown;
    $("t-route").textContent = frame.route;
    $("t-departs").textContent = frame.departure
      ? frame.departure.replace(/^0/, "") + " am" : "—";
  }
  paintPlatform(frame, Boolean(options.rewind));

  $("note").hidden = !frame.note;
  if (frame.note) $("note-text").textContent = frame.note;

  // evidence
  $("evidence").innerHTML = (frame.evidence || []).map((item) => `
    <li><span class="kind">${esc(item.kind)}</span>
      <span>${esc(item.proves)}<code>${esc(item.id)}</code></span></li>`).join("")
    || `<li><span class="kind">—</span><span>No records qualified.</span></li>`;

  const total = (frame.ignored || []).reduce((sum, one) => sum + one.count, 0);
  $("ignored-wrap").hidden = total === 0;
  $("ignored-count").textContent = total ? `(${total})` : "";
  $("ignored").innerHTML = (frame.ignored || []).map((one) =>
    `<li><b>${one.count}</b> ${esc(one.what)} — ${esc(one.why)}</li>`).join("");

  // the right panel announces only what changed
  if (!options.quiet) narrate(frame, previous, index, frames);

  // the rule in play
  const rule = ruleFor(frame, previous);
  $("rule-card").hidden = !rule;
  if (rule) { $("rule-title").textContent = rule.title; $("rule-body").textContent = rule.body; }

  // scene heading, with where we are in the morning
  const atEnd = index === frames.length - 1;
  $("scene-when").textContent =
    `${clockLabel(frame.clock)} am · minute ${index + 1} of ${frames.length}`;
  if (!state.playing) {
    $("play-label").textContent = atEnd ? "Replay the morning" : "Play the morning";
  }

  // graded output
  $("raw").textContent = JSON.stringify(frame.groups, null, 1);

  // Feed. While playing, only this minute's events land — that is the
  // point of a live feed. On a jump or a scrub, rebuild the whole history
  // up to here, so the panel always matches the clock above it.
  if (options.rewind) {
    $("feed").innerHTML = "";
    for (const event of state.film.events) {
      if (event.minute <= frame.minute) addEvent(event);
    }
  } else {
    for (const event of state.film.events) {
      if (event.minute === frame.minute) addEvent(event);
    }
  }
}


/* After a case loads, show what is about to happen and stop. Nothing runs
   until the user asks — landing mid-simulation is disorienting. */
/* Enable or disable the transport. Nothing to play means nothing to press. */
function transport(on) {
  for (const id of ["play", "restart", "scrub", "speed"]) {
    const node = $(id);
    if (node) node.disabled = !on;
  }
}

function beReady(scenario) {
  const first = state.film.frames[0];
  const last = state.film.frames[state.film.frames.length - 1];

  $("case-name").textContent = scenario.title;
  $("case-sub").textContent = scenario.sub;
  $("case-strip").hidden = false;
  $("play").classList.add("ready");
  $("play-label").textContent = "Play the morning";
  $("ready-hint").hidden = false;

  emit("lookup", first.clock, "Ready — press play",
    `${first.name || "This rider"} is standing at Gate ${state.standingAt} at ` +
    `${clockLabel(first.clock)}, and the morning runs to ` +
    `${clockLabel(last.clock)}. Right now Chief says: “${first.headline}”. ` +
    `Watch what the records do to that answer.`);
}

/* ───────────────── the live narration stream ─────────────────
   Cards are emitted only when something actually changes, so the right
   panel reads as a running commentary rather than a wall of data. */

function clearStream() { $("stream").innerHTML = ""; state.said = {}; }

function emit(kind, clock, title, body, extra = "") {
  const item = document.createElement("li");
  item.className = `ev ${kind}`;
  item.innerHTML = `
    <div class="ev-top">
      <span class="ev-when">${esc(clockLabel(clock))}</span>
      <span class="ev-kind">${esc(kind)}</span>
    </div>
    <h4>${esc(title)}</h4>
    ${body ? `<p>${esc(body)}</p>` : ""}${extra}`;
  $("stream").prepend(item);
  while ($("stream").children.length > 40) $("stream").lastChild.remove();
}

/* The sticky summary at the top of the right panel. */
function setNow(frame) {
  const map = { board: "is-board", hold: "is-hold",
                cancelled: "is-stop", unknown: "is-stop" };
  $("now").className = `now ${map[frame.status] || ""}`;
  $("now-when").textContent = `${clockLabel(frame.clock)} am · ${frame.name || "unknown rider"}`;
  $("now-pill").textContent = { board: "Board", hold: "Checking",
    cancelled: "Cancelled", unknown: "Not confirmed" }[frame.status] || frame.status;
  $("now-pill").className = `pill ${frame.status}`;
  $("now-title").textContent = frame.headline;
  $("now-body").textContent = (frame.lines && frame.lines[0]) || "";
}

/* Everything that should be announced for this minute. */
function narrate(frame, previous, index, frames) {
  setNow(frame);

  // records landing, straight from the dataset
  for (const event of state.film.events) {
    if (event.minute !== frame.minute) continue;
    emit("record", event.clock,
         event.text.charAt(0).toUpperCase() + event.text.slice(1),
         event.route ? `on ${event.route}` : "",
         `<code>${esc(event.id)}</code>`);
  }

  if (!previous) return;

  // the gate moving, or being taken away
  if (previous.gate !== frame.gate) {
    if (frame.gate === null) {
      emit("hold", frame.clock, "Gate withheld",
        "The approved sheet has moved but no boarding-staff confirmation is " +
        "readable this minute. One record never authorises a walk, so Chief " +
        "says to ask the transport desk.");
    } else if (previous.gate === null) {
      emit("decide", frame.clock, `Gate ${frame.gate} confirmed`,
        `Two independent records now name the same gate, so ${frame.route} ` +
        `can be announced.`);
    } else {
      emit("decide", frame.clock, `Gate changed to ${frame.gate}`,
        `${frame.route} moves from Gate ${previous.gate} to Gate ${frame.gate}.`);
    }
  }

  // the rider's own bus changing under them
  if (previous.route && previous.route !== frame.route) {
    emit("decide", frame.clock, `Bus changed to ${frame.route}`,
      "A replacement pass has been received. A pass counts from the minute " +
      "it lands, not the minute it was sent.");
  }

  // privacy
  if (previous.note && !frame.note) {
    emit("privacy", frame.clock, "Private note withdrawn",
      "From this minute it is gone from the answer, the explanation and the " +
      "trace. Chief does not even report that something was withheld — " +
      "saying so would leak that it existed.");
  }

  // the shortcut that just became wrong
  const wrong = shortcutsWrong(frame);
  const was = state.said.wrong;
  if (wrong.length && JSON.stringify(wrong) !== JSON.stringify(was)) {
    emit("risk", frame.clock,
      wrong.length === 1 ? "A shortcut just became wrong"
                         : `${wrong.length} shortcuts are now wrong`,
      "Computed from the same records, not scripted.",
      `<ul class="ev-rows">${wrong.map((row) =>
        `<li><span>${row.what}</span><b>${esc(row.said)}</b></li>`).join("")}</ul>`);
  }
  state.said.wrong = wrong;
}

function shortcutsWrong(frame) {
  const naive = frame.naive || {};
  const out = [];
  if (naive.email && naive.email.gate !== frame.gate) {
    out.push({ what: `the rider's own email (${clockLabel(naive.email.clock)})`,
               said: `Gate ${naive.email.gate}` });
  }
  if (naive.revision && naive.revision.gate !== frame.gate) {
    out.push({ what: `the highest revision (${naive.revision.kind} rev ${naive.revision.revision})`,
               said: `Gate ${naive.revision.gate}` });
  }
  if (naive.name && naive.name.sharing > 1) {
    out.push({ what: `matching on the name "${naive.name.name}"`,
               said: `${naive.name.sharing} people` });
  }
  return out;
}


/* Did they make the bus? Emitted once, when the morning runs out. */
function tellOutcome() {
  if (!state.film) return;
  const frames = state.film.frames;
  const frame = frames[frames.length - 1];
  const here = state.standingAt;
  const gate = frame.gate;
  const departs = toMinutes(frame.departure);
  const WALK = 4, BUFFER = 1;

  let decided = frame.minute;
  for (let i = frames.length - 1; i >= 0; i -= 1) {
    if (frames[i].gate !== gate) break;
    decided = frames[i].minute;
  }

  if (gate === null) {
    emit("hold", frame.clock, "Journey ends unconfirmed",
      `By ${clockLabel(frame.clock)} the records still disagree, so Chief ` +
      `never named a gate. ${frame.name || "The rider"} is sent to the ` +
      `transport desk. That is the honest answer — and it is the dispatch ` +
      `process, not the software, that has to close the gap.`);
    return;
  }
  if (!departs) {
    emit("outcome decide", frame.clock, `Gate ${gate} confirmed`,
      "This bus carries no departure time, so the deadline cannot be judged.");
    return;
  }
  if (gate === here) {
    emit("outcome decide", frame.clock, `Stayed at Gate ${here} — and boarded`,
      `${frame.route} really does leave from Gate ${here}. The shout in the ` +
      `concourse was about somebody else's bus, and walking would have cost ` +
      `${WALK} minutes each way with no time to walk back.`);
    return;
  }
  const latest = departs - WALK - BUFFER;
  const made = decided <= latest;
  emit(made ? "outcome decide" : "outcome risk", frame.clock,
    made ? `Walked to Gate ${gate} — and boarded`
         : `Told too late to reach Gate ${gate}`,
    made
      ? `Chief named Gate ${gate} at ${clockLabel(pad(decided))}. It is ${WALK} ` +
        `minutes between the gates and ${frame.route} leaves at ` +
        `${clockLabel(pad(departs))}, so leaving any time before ` +
        `${clockLabel(pad(latest))} boards with a minute to spare.`
      : `The gate was only confirmed at ${clockLabel(pad(decided))}, and ` +
        `${clockLabel(pad(latest))} was the last moment a ${WALK}-minute walk ` +
        `could still make the ${clockLabel(pad(departs))} departure.`);
}

function toMinutes(face) {
  if (!face) return 0;
  const [hour, minute] = face.split(":").map(Number);
  return hour * 60 + minute;
}


/* ───────────────── the platform ─────────────────
   Where the rider is standing, where their bus is, and whether the answer
   just told them to move. The scenario says which gate they start at; the
   other gate is wherever the answer sends them. */

const PLATFORM = { a: 129, b: 511, think: 252 };

function paintPlatform(frame, quick) {
  const walker = $("walker");
  const legs = $("legs");
  const here = state.standingAt;                 // the gate they are at
  const gate = frame.gate;

  // Label the far gate with whatever the answer names, so the scene is
  // true for any rider rather than hardcoded to Gate 7.
  const far = (gate !== null && gate !== here) ? gate : state.farGate;
  state.farGate = far;
  $("gate-b-label").textContent = far === null || far === undefined
    ? "OTHER GATE" : `GATE ${far}`;
  $("g-gate-a").querySelector("text").textContent = `GATE ${here}`;

  const route = frame.route || "";
  $("bus-a-route").textContent = route;
  $("bus-b-route").textContent = route;

  let x = PLATFORM.a;
  let walking = false;
  let verdict = "";
  let tone = "";

  if (frame.status === "hold" || frame.route === null) {
    // Nothing confirmed: the rider waits where they are.
    x = PLATFORM.a;
    verdict = frame.route === null ? "nothing to board yet" : "waiting — gate unconfirmed";
    tone = "hold";
    $("walker-think").setAttribute("opacity", "1");
    $("bus-a").classList.add("bus-dim");
    $("bus-b").classList.add("bus-dim");
    $("bus-a").classList.remove("bus-live");
    $("bus-b").classList.remove("bus-live");
  } else {
    $("walker-think").setAttribute("opacity", "0");
    const stay = gate === here;
    x = stay ? PLATFORM.a : PLATFORM.b;
    walking = !stay;
    verdict = stay ? `stay at Gate ${here}` : `walk to Gate ${gate}`;
    tone = "go";
    $("bus-a").classList.toggle("bus-dim", !stay);
    $("bus-b").classList.toggle("bus-dim", stay);
    $("bus-a").classList.toggle("bus-live", stay);
    $("bus-b").classList.toggle("bus-live", !stay);
  }

  $("bus-a-route").setAttribute("opacity", route ? "1" : "0");
  $("bus-b-route").setAttribute("opacity", route ? "1" : "0");

  const moving = walker.dataset.x !== String(x);
  walker.dataset.x = String(x);
  walker.classList.toggle("quick", quick);      // scrubbing should snap
  walker.setAttribute("transform", `translate(${x},0)`);

  legs.classList.toggle("walking", walking && moving && !quick);
  if (walking && moving) {
    clearTimeout(state.legTimer);
    state.legTimer = setTimeout(() => legs.classList.remove("walking"), 1700);
  }

  const badge = $("plat-verdict");
  badge.textContent = verdict ? `· ${verdict}` : "";
  badge.className = tone;
}

/* ───────────────── device motion ───────────────── */

/* Re-run a CSS animation that may already have played on this element.
   classList throws on an empty token, so an absent class means "just
   restart whatever animation the element already declares". */
function replay(element, className) {
  if (!element) return;
  if (!className) {
    element.style.animation = "none";
    void element.offsetWidth;          // force reflow
    element.style.animation = "";
    return;
  }
  element.classList.remove(className);
  void element.offsetWidth;
  element.classList.add(className);
}

/* A touch blip on the screen, so the device looks operated rather than
   merely updated. */
function tapAt(x, y) {
  const tap = $("tap");
  tap.style.left = `${x}px`;
  tap.style.top = `${y}px`;
  replay(tap, "go");
}

/* An in-device push notification, the way the rider would actually be
   told. Only fires on a real change. */
function notify(frame, previous, override) {
  const push = $("push");
  let text = override;
  if (!text) {
    if (frame.status === "hold") text = "We’re still checking your gate.";
    else if (frame.gate !== null && previous && previous.gate !== frame.gate) {
      text = `${frame.route} now boards at Gate ${frame.gate}.`;
    } else if (previous && previous.route !== frame.route && frame.route) {
      text = `Your bus has changed to ${frame.route}.`;
    }
  }
  if (!text) return;

  $("push-text").textContent = text;
  push.hidden = false;
  push.classList.remove("is-leaving");
  replay(push, "");
  clearTimeout(state.pushTimer);
  state.pushTimer = setTimeout(() => {
    push.classList.add("is-leaving");
    setTimeout(() => { push.hidden = true; }, 300);
  }, 2600);
}

function addEvent(event) {
  const item = document.createElement("li");
  item.className = `${event.kind}${event.shape === "lapses" ? " lapse" : ""}`;
  item.innerHTML = `<span class="when">${esc(clockLabel(event.clock))}</span>
    <span>${esc(event.text)}${event.route ? ` · ${esc(event.route)}` : ""}
    <span class="idbit">${esc(event.id)}</span></span>`;
  $("feed").prepend(item);
}

/* ───────────────────────── dataset sheet ───────────────────────── */

function drawDesk() {
  const counts = state.desk.counts;
  $("desk-facts").innerHTML = [
    ["Folder", state.desk.folder],
    ["Employees", counts.staff],
    ["Address records", counts.aliases],
    ["Emails", counts.mail],
    ["— with a usable pass line", counts.mail - state.desk.mail_without_pass],
    ["Dispatch records", counts.dispatch],
    ["Personal notes", counts.notes],
    ["Questions in file", state.desk.questions],
  ].map(([term, value]) =>
    `<dt>${esc(term)}</dt><dd>${esc(typeof value === "number"
      ? value.toLocaleString() : String(value))}</dd>`).join("");
  drawUpdates();
}

/* The live changes are built from whichever scenario is loaded. They used
   to hardcode one trip id, which only exists in the 1,000-person dataset —
   so on the 10,000 app they injected records nobody was riding and the
   buttons looked broken. Derive them instead. */
function drawSim() {
  const host = $("sim");
  host.innerHTML = "";

  if (!state.trip) {
    host.innerHTML = `<p class="hint">Load a scenario whose rider holds a
      boarding pass, and the live changes for their bus appear here.</p>`;
    return;
  }

  const day = state.desk.day;
  const when = (minute) => `${day}T${pad(minute)}+05:30`;
  const late = state.film.last - 1;
  const route = state.route;
  const sheetId = `live-sheet-${route}`;

  const moves = [
    { label: `Transport move ${route} again, to Gate 9`,
      hint: `approved sheet, revision 99, posted ${clockLabel(pad(late))} — nobody has confirmed it`,
      body: { table: "dispatch", row: {
        id: sheetId, org: "TW", trip: state.trip, route, day,
        at: when(late), revision: 99, kind: "sheet", status: "approved",
        gate: 9, access_ends: null, departure: "09:10" } } },

    { label: "Boarding staff confirm Gate 9",
      hint: "confirmed marshal, revision 99 — now two records agree again",
      body: { table: "dispatch", row: {
        id: `live-marshal-${route}`, org: "TW", trip: state.trip, route, day,
        at: when(late), revision: 99, kind: "marshal", status: "confirmed",
        gate: 9, access_ends: null, departure: "09:10" } } },

    { label: "Correct that sheet in place, to Gate 8",
      hint: "same record id, amended — a fix, not a replay",
      body: { table: "dispatch", replace: true, row: {
        id: sheetId, org: "TW", trip: state.trip, route, day,
        at: when(late), revision: 99, kind: "sheet", status: "approved",
        gate: 8, access_ends: null, departure: "09:10" } } },

    { label: "Replay the last record unchanged",
      hint: "identical id and contents — the index should refuse it",
      body: { table: "dispatch", row: {
        id: sheetId, org: "TW", trip: state.trip, route, day,
        at: when(late), revision: 99, kind: "sheet", status: "approved",
        gate: 8, access_ends: null, departure: "09:10" } } },
  ];

  for (const move of moves) {
    const button = document.createElement("button");
    button.type = "button";
    button.innerHTML = `${esc(move.label)}<small>${esc(move.hint)}</small>`;
    button.onclick = async () => {
      const reply = await post("/api/update", move.body);
      await drawUpdates();
      flash(reply.duplicate
        ? `Replayed ${move.body.row.id} — already in the index, ignored, answer unchanged.`
        : reply.corrected
        ? `Corrected ${move.body.row.id} in place. No stale copy left behind.`
        : `Applied ${move.body.row.id}, touching ${reply.touched.length} index key(s).`);
      if (state.current) {
        await choose(state.current);
        paint(state.film.frames.length - 1, { rewind: true });
      }
    };
    host.append(button);
  }
}

function pad(minute) {
  return `${String(Math.floor(minute / 60)).padStart(2, "0")}:${
    String(minute % 60).padStart(2, "0")}`;
}

async function drawUpdates() {
  state.desk = await (await fetch("/api/desk")).json();
  $("updates").innerHTML = state.desk.updates.map((one) =>
    `<li>${esc(one.table)} ${esc(one.id || "?")} ${
      one.duplicate ? "<i>duplicate, ignored</i>"
      : one.corrected ? `<b>corrected in place</b> · ${one.touched.length} key(s)`
      : `<b>applied</b> · ${one.touched.length} key(s)`}</li>`).join("");
}

/* ───────────────────────── wiring ───────────────────────── */

function wire() {
  $("play").onclick = () => (state.playing ? pause() : play());
  $("restart").onclick = () => { pause(); $("feed").innerHTML = ""; paint(0, { rewind: true }); };
  $("scrub").oninput = (event) => { pause(); paint(Number(event.target.value), { rewind: true }); };
  $("speed").onchange = () => { if (state.playing) tick(); };

  $("scanner").onclick = () => { $("sheet").hidden = false; };
  $("sheet-close").onclick = closeSheet;
  $("sheet").addEventListener("click", (event) => {
    if (event.target === $("sheet")) closeSheet();
  });

  $("stream-clear").onclick = clearStream;
  $("change-case").onclick = () => {
    pause();
    transport(false);
    $("chooser").hidden = false;
    $("case-strip").hidden = true;
    $("ready-hint").hidden = true;
    for (const button of document.querySelectorAll(".scn")) {
      button.setAttribute("aria-pressed", "false");
    }
  };
  $("show-index").onclick = showIndexing;
  $("index-close").onclick = () => { $("index-sheet").hidden = true; };
  $("index-sheet").addEventListener("click", (event) => {
    if (event.target === $("index-sheet")) $("index-sheet").hidden = true;
  });

  document.addEventListener("keydown", (event) => {
    if (event.key === "Escape") { closeSheet(); $("index-sheet").hidden = true; }
    if (event.key === " " && event.target === document.body) {
      event.preventDefault();
      state.playing ? pause() : play();
    }
    if (event.key === "ArrowRight" && state.film) {
      pause(); paint(Math.min(state.at + 1, state.film.frames.length - 1), { rewind: true });
    }
    if (event.key === "ArrowLeft" && state.film) {
      pause(); paint(Math.max(state.at - 1, 0), { rewind: true });
    }
  });
  drawSim();
}

function closeSheet() { $("sheet").hidden = true; }

/* ───────────────── how the index is built ───────────────── */

async function showIndexing() {
  const panel = $("index-sheet");
  panel.hidden = false;
  $("build").innerHTML = `<p class="hint">Rebuilding from the files…</p>`;
  $("idx").innerHTML = "";
  $("build-foot").textContent = "";

  const report = await (await fetch("/api/indexing")).json();
  const widest = Math.max(...report.tables.map((one) => one.read));

  $("build").innerHTML = report.tables.map((one, index) => {
    const kept = one.indexed;
    const skipped = one.skipped || 0;
    const dropped = one.dropped || 0;
    const scale = (value) => `${(value / widest) * 100}%`;
    return `
      <div class="build-row" style="animation-delay:${index * 90}ms">
        <span class="build-file">${esc(one.name)}.jsonl</span>
        <span class="bar">
          <i class="kept" style="width:${scale(kept)}"></i>
          <i class="skipped" style="width:${scale(skipped)}"></i>
          <i class="dropped" style="width:${scale(dropped)}"></i>
        </span>
        <span class="build-num"><b>${kept.toLocaleString()}</b> of ${
          one.read.toLocaleString()} · ${one.seconds.toFixed(2)}s</span>
        ${skipped ? `<span class="build-note">${skipped.toLocaleString()} set
          aside — ${esc(one.why)}</span>` : ""}
      </div>`;
  }).join("");

  $("idx").innerHTML = report.indexes.map((one) => `
    <div class="idx-row">
      <span class="name">${esc(one.name)}</span>
      <span class="size"><b>${one.keys.toLocaleString()}</b> keys ·
        ${one.rows.toLocaleString()} rows</span>
      <span class="key">keyed by ${esc(one.key)}</span>
      <span class="size"></span>
      <span class="about">${esc(one.about)}</span>
    </div>`).join("");

  const rows = report.indexes.reduce((sum, one) => sum + one.rows, 0);
  $("build-foot").innerHTML =
    `Built in <b>${report.seconds.toFixed(2)} seconds</b>, once.
     ${rows.toLocaleString()} rows filed across
     ${report.indexes.length} dictionaries — after which each of the
     ${report.questions.toLocaleString()} questions is a handful of lookups
     rather than a scan. Every key begins with the company, so a lookup
     cannot cross between them.`;
}

/* ───────────────────────── bits ───────────────────────── */

async function post(url, body) {
  const reply = await fetch(url, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(body),
  });
  return reply.json();
}

function clockLabel(hhmm) {
  if (!hhmm) return "—";
  const [hour, minute] = hhmm.split(":").map(Number);
  return `${hour % 12 || 12}:${String(minute).padStart(2, "0")}`;
}

function flash(text) {
  let bar = $("flash");
  if (!bar) {
    bar = document.createElement("div");
    bar.id = "flash";
    document.body.append(bar);
  }
  bar.textContent = text;
  bar.style.opacity = "1";
  clearTimeout(bar.timer);
  bar.timer = setTimeout(() => { bar.style.opacity = "0"; }, 4200);
}

function esc(text) {
  return String(text).replace(/[&<>"']/g, (ch) => ({
    "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;",
  }[ch]));
}

/* A thrown error used to leave the Play button dead and silent — the
   worst kind of failure. Surface it instead. */
window.addEventListener("error", (event) =>
  flash("Something broke: " + (event.message || "see the console")));

boot().catch((problem) => {
  console.error(problem);
  flash("Could not start the simulation: " + problem.message);
});

/* ═══════════════════════ the four parts ═══════════════════════
   The story sets four smaller problems beside the shuttle. Each is solved
   in the practice folder and graded by its own checker; these views show
   the working, not a retelling. */

const PARTS = [
  { key: "people",  n: "01", title: "Who should Dev contact?" },
  { key: "memory",  n: "02", title: "What should Chief remember?" },
  { key: "context", n: "03", title: "Can Dev print the new sign?" },
  { key: "rush",    n: "04", title: "Can everyone get the update in time?" },
];

function setMode(parts) {
  $("mode-sim").classList.toggle("on", !parts);
  $("mode-parts").classList.toggle("on", parts);
  $("mode-sim").setAttribute("aria-selected", String(!parts));
  $("mode-parts").setAttribute("aria-selected", String(parts));
  $("stage").hidden = parts;
  $("parts-stage").hidden = !parts;
  $("scenarios").style.visibility = parts ? "hidden" : "";
  if (parts) { pause(); if (!state.partsDrawn) drawPartTabs(); }
}

function drawPartTabs() {
  state.partsDrawn = true;
  const tabs = $("part-tabs");
  tabs.innerHTML = "";
  PARTS.forEach((part, index) => {
    const button = document.createElement("button");
    button.className = "part-tab";
    button.type = "button";
    button.setAttribute("role", "tab");
    button.setAttribute("aria-selected", String(index === 0));
    button.innerHTML = `<span>Part ${part.n}</span><b>${esc(part.title)}</b>`;
    button.onclick = () => openPart(part.key);
    button.dataset.key = part.key;
    tabs.append(button);
  });
  openPart("people");
}

async function openPart(key) {
  for (const tab of document.querySelectorAll(".part-tab")) {
    tab.setAttribute("aria-selected", String(tab.dataset.key === key));
  }
  const body = $("part-body");
  body.innerHTML = `<div class="part-wrap"><p class="part-lede">Loading…</p></div>`;
  const got = await (await fetch(`/api/part/${key}`)).json();
  if (got.error) {
    body.innerHTML = `<div class="part-wrap"><div class="pcard">
      <h2>Practice data not found</h2>
      <p>This view needs <code>practice/data/</code> beside the shuttle files.</p>
    </div></div>`;
    return;
  }
  ({ people: drawPeople, memory: drawMemory,
     context: drawContext, rush: drawRush }[key])(got, body);
}

/* ── 01 ── */
function drawPeople(data, body) {
  body.innerHTML = `<div class="part-wrap">
    <div class="part-lede">
      <h2>Who should Dev contact?</h2>
      <p>Dev needs the Priya Rao who manages boarding on ${esc(data.route)}.
      Five directory rows answer to that name. Only one of them is a person
      he can hand a job to.</p>
      <span class="verdict">${data.asks.length} asks · all graded correct</span>
    </div>

    <div class="pgrid">
      <div class="pcard">
        <span class="eyebrow">Everyone called “Priya Rao”</span>
        ${data.candidates.map((one) => `
          <div class="cand ${one.usable ? "usable" : ""}">
            <span class="cid">${esc(one.id)}</span>
            <span class="cwhy">${esc(one.why)}</span>
            <span class="cmark">${one.usable ? "contactable" : "excluded"}</span>
          </div>`).join("")}
        <p style="font-size:12px;color:var(--ink-soft);margin-top:9px">
          ${data.shape.members.toLocaleString()} members ·
          ${data.shape.active_members.toLocaleString()} active ·
          ${data.shape.deactivated_members} deactivated ·
          ${data.shape.invites} invitations · ${data.shape.orphans} orphans.
          An invitation is still pending and an orphan has lost its user —
          neither is a member.</p>
      </div>

      <div class="pcard">
        <span class="eyebrow">What Dev gets back, depending on how he asks</span>
        <div class="asks">
          ${data.asks.map((one) => `
            <div class="ask">
              <span class="what">“${esc(one.asked)}”${
                one.role ? ` · role ${esc(one.role)}` : ""}</span>
              <span class="act ${one.action}">${esc(one.action)}</span>
              <span class="who">${esc(one.user || "—")}</span>
              <span class="reads">${esc(one.reads)}</span>
            </div>`).join("")}
        </div>
      </div>
    </div>
  </div>`;
}

/* ── 02 ── */
function drawMemory(data, body) {
  body.innerHTML = `<div class="part-wrap">
    <div class="part-lede">
      <h2>What should Chief remember?</h2>
      <p>At 8:54 Mira deletes a private reminder. At 8:58 she asks what the
      plan said at 8:43. Both must be true at once: the old gate comes back,
      the reminder does not.</p>
      <span class="verdict">two clocks, kept apart</span>
    </div>

    <div class="pcard">
      <span class="eyebrow">The gate on ${esc(data.route)}, over the morning</span>
      <div class="gatebar">
        ${data.gates.map((one) => `
          <i class="${one.start <= "08:52" && (one.end || "99") > "08:52" ? "now" : ""}">
            Gate ${one.value}<br>${esc(one.start)} → ${esc(one.end || "open")}</i>`).join("")}
      </div>
      <p style="font-size:12px;color:var(--ink-soft);margin:0">
        A value runs from <b>start</b> inclusive to <b>end</b> exclusive, so
        Gate 4 ends at the exact minute Gate 7 begins.</p>
    </div>

    <div class="pcard">
      <span class="eyebrow">Her questions, and what each is allowed to see</span>
      <table class="ptable">
        <thead><tr><th>asked at</th><th>about</th><th>gate</th><th>note</th><th>sources</th></tr></thead>
        <tbody>${data.rows.map((one) => `
          <tr class="${one.historical ? "star" : ""}">
            <td class="m">${esc(one.at)}</td>
            <td class="m">${esc(one.as_of || "now")}</td>
            <td class="m">${one.gate}</td>
            <td>${one.note ? esc(one.note)
                  : `<span class="gone">withheld</span>`}</td>
            <td class="m">${one.sources.length}</td>
          </tr>`).join("")}</tbody>
      </table>
      <p style="font-size:12px;color:var(--ink-soft);margin:10px 0 0">
        The highlighted row is the one that matters: asked at 8:58
        <em>about</em> 8:43. The gate reaches back and returns 4. The note
        does not — <b>reaching back in time is not a way round a
        deletion</b>.</p>
    </div>
  </div>`;
}

/* ── 03 ── */
function drawContext(data, body) {
  body.innerHTML = `<div class="part-wrap">
    <div class="part-lede">
      <h2>Can Dev print the new sign?</h2>
      <p>A printed sign is a physical object people walk towards, so the
      approved sheet and the marshal's confirmation must agree before one is
      made. If either is missing, Dev waits.</p>
    </div>
    ${data.cases.map((one) => `
      <div class="pcard">
        <span class="eyebrow">${esc(one.route)} ·
          ${one.action === "print" ? "print" : "hold"} —
          ${esc(one.reason)}</span>
        <div class="pgrid">
          <div>
            ${authRow("approved sheet", one.sheet)}
            ${authRow("marshal check", one.board)}
          </div>
          <div>
            <div class="budget">
              <i class="cite" style="width:${pct(citeCost(one), one.budget)}"></i>
              <i class="extra" style="width:${pct(one.spent - citeCost(one), one.budget)}"></i>
            </div>
            <div class="budget-key">
              <span><b>${one.spent}</b> of ${one.budget} units</span>
              <span>${one.extras.length} guide topic${
                one.extras.length === 1 ? "" : "s"} added</span>
            </div>
            ${one.extras.length ? `<p style="font-size:12px;color:var(--ink-soft);margin:9px 0 0">
              Cheapest guide per topic, in ascending cost — which is what
              maximises how many distinct topics fit:
              ${one.extras.map((e) => `${esc(e.topic)} (${e.cost})`).join(", ")}.</p>` : ""}
            <p style="font-size:12px;color:var(--ink-soft);margin:9px 0 0">
              Set aside: ${one.ignored.map((i) =>
                `${i.count} ${esc(i.why)}`).join("; ")}.</p>
          </div>
        </div>
      </div>`).join("")}
  </div>`;
}

function authRow(label, block) {
  if (!block) {
    return `<div class="auth missing"><span class="k">${esc(label)}</span>
      <span class="v">nothing readable — so nothing can be printed</span></div>`;
  }
  return `<div class="auth"><span class="k">${esc(label)}</span>
    <span class="v">revision ${block.rev} · <b>Gate ${block.gate}</b> ·
      ${block.cost} units<code>${esc(block.id)}</code></span></div>`;
}
function citeCost(one) {
  return (one.sheet ? one.sheet.cost : 0) + (one.board ? one.board.cost : 0);
}
function pct(value, total) { return `${Math.max(0, (value / total) * 100)}%`; }

/* ── 04 ── */
async function drawRush(data, body, workers) {
  const span = 26000;                        // the slice of the schedule drawn
  body.innerHTML = `<div class="part-wrap">
    <div class="part-lede">
      <h2>Can everyone get the update in time?</h2>
      <p>Everyone who opened the app needs the full briefing within
      ${(data.open_deadline / 1000)} seconds; everyone else within
      ${(data.deadline / 1000)}. At this size it is a capacity problem, and
      the arithmetic settles it before any scheduling.</p>
    </div>

    <div class="pcard">
      <div style="display:flex;justify-content:space-between;align-items:center;gap:12px;flex-wrap:wrap">
        <span class="eyebrow" style="margin:0">Result</span>
        <div class="wtoggle">
          <button class="${data.workers === 24 ? "on" : ""}" data-w="24">24 workers</button>
          <button class="${data.workers === 20 ? "on" : ""}" data-w="20">20 — the live change</button>
        </div>
      </div>
      <div class="sums" style="margin-top:11px">
        <div class="sum good"><b>${data.jobs.toLocaleString()}</b><span>reached, every one exactly once</span></div>
        <div class="sum"><b>${data.full.toLocaleString()}</b><span>full briefings, of a ${data.ceiling.toLocaleString()} ceiling</span></div>
        <div class="sum ${data.open_late ? "warn" : "good"}"><b>${data.open_late}</b><span>open-app users late</span></div>
        <div class="sum ${data.over ? "warn" : "good"}"><b>${data.over}</b><span>past ${(data.deadline / 1000)}s</span></div>
        <div class="sum"><b>${(data.last_ms / 1000).toFixed(1)}s</b><span>last delivery</span></div>
      </div>
    </div>

    <div class="pcard">
      <span class="eyebrow">Why that is the ceiling</span>
      <p class="calc">
        ${data.workers} workers × ${(data.deadline / 1000)}s = <b>${data.capacity_ms.toLocaleString()} ms</b> of worker time<br>
        − ${data.failures} failures × ${data.failure_ms} ms = <b>${(data.failures * data.failure_ms).toLocaleString()} ms</b> that buys nothing<br>
        − ${data.jobs.toLocaleString()} × ${data.basic_ms} ms = <b>${(data.jobs * data.basic_ms).toLocaleString()} ms</b> floor, everyone gets something<br>
        ÷ ${data.full_ms - data.basic_ms} ms per upgrade = <span class="em">${data.ceiling.toLocaleString()} full briefings affordable</span>
      </p>
      <p style="font-size:12.5px;color:var(--ink-soft);margin:4px 0 0">
        This schedule reaches <b>${data.full.toLocaleString()}</b> with the
        fleet ${((data.busy_ms / data.capacity_ms) * 100).toFixed(1)}% busy.
        The shortfall is the capacity, not the packing.</p>
    </div>

    <div class="pcard">
      <span class="eyebrow">The first ${data.lanes.length} workers, first ${span / 1000} seconds</span>
      <div class="gantt">
        ${data.lanes.map((lane) => `
          <div class="lane">
            <span class="wn">worker ${lane.worker}</span>
            <span class="track">${lane.runs.map((run) => `
              <i class="run ${run.failed ? "failed" : run.mode}${run.open ? " open" : ""}"
                 style="left:${(run.start / span) * 100}%;width:${(run.span / span) * 100}%"
                 title="${run.failed ? "failed attempt" : run.mode}"></i>`).join("")}
            </span>
          </div>`).join("")}
      </div>
      <div class="gantt-key">
        <span><i style="background:var(--navy-700)"></i>full briefing</span>
        <span><i style="background:var(--cyan-500)"></i>basic</span>
        <span><i style="background:var(--stop)"></i>failed attempt, retried after 2s</span>
        <span><i style="background:var(--navy-700);box-shadow:inset 0 0 0 2px #fff"></i>opened the app</span>
      </div>
    </div>
  </div>`;

  for (const button of body.querySelectorAll(".wtoggle button")) {
    button.onclick = async () => {
      const got = await (await fetch(`/api/part/rush?workers=${button.dataset.w}`)).json();
      drawRush(got, body);
    };
  }
}

$("mode-sim").onclick = () => setMode(false);
$("mode-parts").onclick = () => setMode(true);
