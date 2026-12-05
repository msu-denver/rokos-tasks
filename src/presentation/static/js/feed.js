/*
File: feed.js
Description: Styles exact prompt values, updates stage prompts, and
    appends Overlord reactions to the scrolling dialogue feed.
Author(s): Tyler Black, Steph Rivera
*/

function format_message(message) {
  const parts = message.textContent.split(/`([^`\n]+)`/);
  message.replaceChildren(...parts.map((part, index) => {
    if (index % 2 === 0) return part;
    const code = document.createElement("code");
    code.textContent = part;
    return code;
  }));
}

export function init_feed(feed) {
  for (const message of feed.children) format_message(message);

  feed.addEventListener("scroll", () => {
    feed.classList.toggle("game-feed--scrolled", feed.scrollTop > 0);
  }, {passive: true});
}

// A new stage replaces the pinned prompt.
export function show_prompt(feed, text) {
  const prompt = document.createElement("p");
  prompt.dataset.testid = "game-prompt";
  prompt.textContent = text;
  format_message(prompt);
  feed.replaceChildren(prompt);
  feed.scrollTop = 0;
  feed.classList.remove("game-feed--scrolled");
}

function update_dialogue_scroll(dialog) {
  dialog.classList.toggle(
    "overlord-dialog--scrolled",
    dialog.scrollTop > 0,
  );
}

function scroll_dialogue_to_end(dialog) {
  dialog.scrollTop = dialog.scrollHeight;
  update_dialogue_scroll(dialog);

  const newest = dialog.lastElementChild;
  const position = dialog.scrollTop;

  // Font loading can change the message height after it is appended.
  document.fonts.ready.then(() => {
    if (
      dialog.lastElementChild === newest &&
      Math.abs(dialog.scrollTop - position) <= 1
    ) {
      dialog.scrollTop = dialog.scrollHeight;
      update_dialogue_scroll(dialog);
    }
  });
}

export function init_dialogue(dialog) {
  scroll_dialogue_to_end(dialog);

  dialog.addEventListener("scroll", () => {
    update_dialogue_scroll(dialog);
  }, {passive: true});
}

// Reactions are separate from the pinned stage prompt.
export function append_dialogue(dialog, line, event = null) {
  if (typeof line !== "string" || !line.trim()) return;

  const message = document.createElement("li");
  message.dataset.testid = "game-dialog-line";
  message.textContent = line;

  if (event !== null) {
    message.dataset.escalationEvent = event;
  }

  dialog.appendChild(message);
  scroll_dialogue_to_end(dialog);
}

const ESCALATION_KEY = "rokos:escalation-dialogue";
const ESCALATION_EVENTS = ["pressure", "critical"];

function load_escalation_state(run_id, stage) {
  const state = {
    run_id,
    stage,
    shown: {},
    last: {},
  };

  try {
    const saved = JSON.parse(
      sessionStorage.getItem(ESCALATION_KEY),
    );

    if (
      saved?.run_id !== run_id ||
      !Number.isInteger(saved.stage) ||
      saved.stage > stage
    ) {
      return state;
    }

    for (const event of ESCALATION_EVENTS) {
      if (typeof saved.last?.[event] === "string") {
        state.last[event] = saved.last[event];
      }

      if (
        saved.stage === stage &&
        typeof saved.shown?.[event] === "string"
      ) {
        state.shown[event] = saved.shown[event];
      }
    }
  } catch {
    // Dialogue remains usable when browser storage is unavailable.
  }

  return state;
}

function save_escalation_state(state) {
  try {
    sessionStorage.setItem(
      ESCALATION_KEY,
      JSON.stringify(state),
    );
  } catch {
    // Storage failure must not interrupt gameplay.
  }
}

export function init_escalation_dialogue(
  dialog,
  options,
  run_id,
  initial_stage,
) {
  const state = load_escalation_state(run_id, initial_stage);

  // Restore reactions from this stage without selecting new lines.
  for (const event of ESCALATION_EVENTS) {
    if (state.shown[event]) {
      append_dialogue(dialog, state.shown[event], event);
    }
  }

  save_escalation_state(state);

  function show(escalation) {
    if (escalation === "calm") return;

    const events = escalation === "critical"
      ? ESCALATION_EVENTS
      : ["pressure"];

    for (const event of events) {
      if (state.shown[event]) continue;

      const candidates = options[event].filter(
        (line) => line !== state.last[event],
      );

      const index = Math.floor(
        Math.random() * candidates.length,
      );
      const line = candidates[index];

      state.shown[event] = line;
      state.last[event] = line;

      append_dialogue(dialog, line, event);
      save_escalation_state(state);
    }
  }

  function advance(stage) {
    if (stage === state.stage) return;

    state.stage = stage;
    state.shown = {};

    save_escalation_state(state);
  }

  return {show, advance};
}
