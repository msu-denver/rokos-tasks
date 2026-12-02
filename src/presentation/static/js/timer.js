/*
File: timer.js
Description: Stage timer (US8): counts down to the deadline the server
    renders into the page, drains the current stage's cell in the stage
    bar, and calls on_expire once when the countdown reaches 00:00.
Author(s): Cameron Greeson
*/

const TICK_MS = 250;

export function format_time(ms) {
  const total = Math.ceil(Math.max(0, ms) / 1000);
  const minutes = String(Math.floor(total / 60)).padStart(2, "0");
  const seconds = String(total % 60).padStart(2, "0");
  return `${minutes}:${seconds}`;
}

export function init_timer(timer_element, stage_bar, on_expire) {
  const stage_ms = Number(timer_element.dataset.stageSeconds) * 1000;
  let deadline = 0;
  let expired = false;
  let interval_id = null;

  function tick() {
    const left = Math.max(0, deadline - Date.now());
    timer_element.textContent = format_time(left);
    const cell = stage_bar.querySelector(".stage-bar-cell--current");
    cell?.style.setProperty("--heat", String(left / stage_ms));
    if (left === 0 && !expired) {
      expired = true;
      on_expire();
    }
  }

  // Count down to a new deadline, such as after a pass or a fail.
  function start(deadline_iso) {
    deadline = Date.parse(deadline_iso);
    expired = false;
    clearInterval(interval_id);
    interval_id = setInterval(tick, TICK_MS);
    tick();
  }

  function stop() {
    clearInterval(interval_id);
    interval_id = null;
  }

  start(timer_element.dataset.deadline);
  return {start, stop};
}