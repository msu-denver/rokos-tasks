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
  part(panel, "game-verdict-reason").textContent = verdict.reason ?? "";
  show_code(part(panel, "game-verdict-traceback"), verdict.traceback);
  show_code(part(panel, "game-verdict-frame"), verdict.last_screen);
  panel.hidden = false;
}

function show_message(panel, message) {
  show_verdict(panel, {passed: false, heading: "", reason: message});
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
