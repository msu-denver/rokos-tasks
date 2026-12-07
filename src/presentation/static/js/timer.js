/*
File: timer.js
Description: Stage countdown, heat bar, automatic submission (US8),
    and difficulty-based Overlord escalation thresholds (US10).
Author(s): Cameron Greeson, Steph Rivera
*/

const TICK_MS = 250;

const ESCALATION_THRESHOLDS = {
  beginner: {pressure: 0.5, critical: 60},
  easy: {pressure: 0.5, critical: 60},
  medium: {pressure: 0.6, critical: 60},
  hard: {pressure: 0.6, critical: 60},
  expert: {pressure: 0.7, critical: 90},
  impossible: {pressure: 0.7, critical: 90},
};

export function format_time(ms) {
  const total = Math.ceil(Math.max(0, ms) / 1000);
  const minutes = String(Math.floor(total / 60)).padStart(2, "0");
  const seconds = String(total % 60).padStart(2, "0");
  return `${minutes}:${seconds}`;
}

function escalation_for(left, stage_ms, thresholds) {
  if (left <= thresholds.critical * 1000) {
    return "critical";
  }

  if (left <= stage_ms * thresholds.pressure) {
    return "pressure";
  }

  return "calm";
}

export function init_timer(
  timer_element,
  stage_bar,
  on_expire,
  on_escalation = () => {},
) {
  const stage_ms = Number(timer_element.dataset.stageSeconds) * 1000;
  const thresholds = ESCALATION_THRESHOLDS[
    timer_element.dataset.difficulty
  ];

  let deadline = 0;
  let expired = false;
  let interval_id = null;

  function tick() {
    const left = Math.max(0, deadline - Date.now());

    timer_element.textContent = format_time(left);

    const cell = stage_bar.querySelector(".stage-bar-cell--current");
    cell?.style.setProperty("--heat", String(left / stage_ms));

    const escalation = escalation_for(left, stage_ms, thresholds);

    if (document.body.dataset.escalation !== escalation) {
      document.body.dataset.escalation = escalation;
    }

    on_escalation(escalation);

    if (left === 0 && !expired) {
      expired = true;
      on_expire();
    }
  }

  // Count down to a new deadline, such as after a pass or a fail.
  function start(deadline_iso) {
    deadline = Date.parse(deadline_iso);
    timer_element.dataset.deadline = deadline_iso;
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