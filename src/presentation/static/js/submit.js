/*
File: submit.js
Description: Submit (US6): sends the editor's code to the grading route,
    keeps the button disabled while the Overlord plays the program, and
    shows the verdict, applies progression (US7), and coordinates
    with local Python execution (US5).
Author(s): Richard Hall, Tyler Black, Steph Rivera, Cameron Greeson
*/

const BUSY_LABEL = "The Overlord is playing your program…";
const FAILED_REQUEST = "Grading is unavailable. This submit didn't count.";
const CONFLICT = 409;
const FINAL_VERDICT_KEY = "rokos:final-verdict";

function part(verdict_panel, test_id) {
  return verdict_panel.querySelector(`[data-testid="${test_id}"]`);
}

function show_code(element, text) {
  element.textContent = text ?? "";
  element.hidden = !text;
}

function show_verdict(panel, verdict) {
  panel.classList.toggle("game-verdict--pass", verdict.passed);

  const heading = part(panel, "game-verdict-heading");
  heading.textContent = verdict.heading;
  heading.hidden = !verdict.heading;

  const reason = part(panel, "game-verdict-reason");
  show_code(reason, verdict.reason);

  const turn = Number.isInteger(verdict.turn) && !verdict.passed
    ? `Turn: ${verdict.turn}`
    : "";
  show_code(part(panel, "game-verdict-turn"), turn);

  const inputs = Array.isArray(verdict.inputs) && !verdict.passed
    ? `Inputs: ${JSON.stringify(verdict.inputs)}`
    : "";
  show_code(part(panel, "game-verdict-inputs"), inputs);

  const screen = part(panel, "game-verdict-screen");
  const frame = part(panel, "game-verdict-frame");
  const has_screen = typeof verdict.last_screen === "string";

  frame.textContent = has_screen ? verdict.last_screen : "";
  frame.hidden = !has_screen;
  screen.hidden = !has_screen;

  show_code(part(panel, "game-verdict-traceback"), verdict.traceback);

  panel.hidden = false;
}

function show_message(panel, message) {
  show_verdict(panel, {passed: false, heading: "", reason: message});
}

function save_final_verdict(run_id, verdict) {
  try {
    sessionStorage.setItem(
      FINAL_VERDICT_KEY,
      JSON.stringify({run_id: String(run_id), verdict}),
    );
  } catch {
    // Unavailable storage must not prevent game progression.
  }
}

function restore_final_verdict(panel) {
  try {
    const saved = sessionStorage.getItem(FINAL_VERDICT_KEY);
    sessionStorage.removeItem(FINAL_VERDICT_KEY);

    if (!saved || !panel.hidden) return;

    const {run_id, verdict} = JSON.parse(saved);

    if (run_id === panel.dataset.finalRun && verdict?.passed === false) {
      show_verdict(panel, verdict);
    }
  } catch {
    // The result screen remains usable without saved feedback.
  }
}

const final_panel = document.querySelector(
  '[data-testid="game-verdict"][data-final-run]',
);

if (final_panel) {
  restore_final_verdict(final_panel);
}

async function post_attempt(button, {code, stage}, auto) {
  const {submitUrl, run, csrfToken} = button.dataset;
  const response = await fetch(submitUrl, {
    method: "POST",
    headers: {
      "Content-Type": "application/json",
      "X-CSRFToken": csrfToken,
    },
    body: JSON.stringify({run_id: Number(run), stage, code, auto}),
  });
  const body = await response.json().catch(() => ({}));
  return {ok: response.ok, status: response.status, body};
}

// get_attempt returns the editor's code and current stage.
// show_console opens the console and announces the verdict.
// on_graded applies progression; on_busy coordinates local execution.
export function init_submit(
  button,
  panel,
  get_attempt,
  show_console,
  on_graded,
  on_busy = () => {},
) {
  const idle_label = button.textContent;

  async function submit({auto = false} = {}) {
    if (button.disabled) return;

    button.disabled = true;
    button.textContent = BUSY_LABEL;

    let reloading = false;

    try {
      on_busy(true);

      const {ok, status, body} = await post_attempt(button, get_attempt(), auto);
      if (status === CONFLICT) {
        // Keep execution controls disabled until the stale page reloads.
        reloading = true;
        window.location.reload();
      } else if (ok) {
        show_verdict(panel, body.verdict);

        if (body.run.status === "lost") {
          save_final_verdict(button.dataset.run, body.verdict);
        }

        on_graded(body);
        reloading = body.run.status !== "in_progress";
      } else {
        show_message(panel, body.message ?? FAILED_REQUEST);
      }
    } catch {
      show_message(panel, FAILED_REQUEST);
    } finally {
      if (!reloading) {
        button.disabled = false;
        button.textContent = idle_label;
        on_busy(false);
        show_console();
      }
    }
  }
  button.addEventListener("click", () => submit());
  return submit;
}
