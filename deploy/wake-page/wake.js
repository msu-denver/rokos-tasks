/*
File: wake.js
Description: Drives the loading page. It asks the wake Function every two
    seconds (which starts the server if it's asleep), moves the loading
    bar toward where the server should be by now, and sends the player to
    the game the moment it answers. Gives up with a retry button after
    config.giveUpSeconds (15 minutes). With reduced motion, the bar steps
    once per poll.
Author(s): Tyler Black
*/

(() => {
  "use strict";

  const config = window.ROKOS_WAKE;
  const CELLS = 24;
  const POLL_MS = 2000;
  const reducedMotion = window.matchMedia("(prefers-reduced-motion: reduce)");

  /** A positive number of seconds from config.js, else the default. */
  function seconds(value, fallback) {
    const number = Number(value);
    return number > 0 ? number : fallback;
  }

  // Defaults keep the page working with an older, cached config.js.
  const REQUEST_TIMEOUT_MS = seconds(config.requestTimeoutSeconds, 20) * 1000;
  const GIVE_UP_MS = seconds(config.giveUpSeconds, 900) * 1000;
  const RESUME_SECONDS = seconds(config.resumeSeconds, 15);
  // Share of the bar for each part: the server waking, then the game.
  const WAKE_SHARE = 0.8;
  const READY_SHARE = 0.97;
  const GAME_START_SECONDS = 12;
  const PHASES = {
    waking: "Waking",
    starting: "Starting",
    ready: "Ready",
  };

  const bar = document.getElementById("wake-bar");
  const phaseLabel = document.getElementById("wake-phase");
  const percentLabel = document.getElementById("wake-percent");
  const failed = document.getElementById("wake-failed");
  const retry = document.getElementById("wake-retry");

  const cells = Array.from({ length: CELLS }, () => {
    const cell = document.createElement("span");
    cell.className = "wake-bar-cell";
    bar.appendChild(cell);
    return cell;
  });

  let startedAt = 0;
  let runningAt = 0;
  let ready = false;
  let shown = 0;
  let pollTimer = 0;

  /** Ease toward 1 with a time constant of `seconds` (never overshoots). */
  function eased(elapsedMs, seconds) {
    return 1 - Math.exp(-elapsedMs / 1000 / seconds);
  }

  /** Where the bar should be now, from 0 to 1. */
  function target(now) {
    if (ready) {
      return 1;
    }
    if (runningAt) {
      const game = eased(now - runningAt, GAME_START_SECONDS);
      return WAKE_SHARE + (READY_SHARE - WAKE_SHARE) * game;
    }
    return WAKE_SHARE * eased(now - startedAt, RESUME_SECONDS);
  }

  function render(phase) {
    shown = Math.max(shown, target(Date.now()));
    const percent = Math.floor(shown * 100);
    const lit = Math.round(shown * CELLS);
    cells.forEach((cell, index) => {
      cell.classList.toggle("wake-bar-cell--lit", index < lit);
    });
    bar.setAttribute("aria-valuenow", String(percent));
    percentLabel.textContent = `${percent}%`;
    if (phase) {
      phaseLabel.textContent = phase;
    }
  }

  function enterGame() {
    ready = true;
    render(PHASES.ready);
    window.clearTimeout(pollTimer);
    window.setTimeout(() => window.location.replace(config.siteUrl), 300);
  }

  function giveUp() {
    window.clearTimeout(pollTimer);
    failed.hidden = false;
    retry.focus();
  }

  async function poll() {
    if (Date.now() - startedAt > GIVE_UP_MS) {
      giveUp();
      return;
    }
    const abort = new AbortController();
    const timer = window.setTimeout(() => abort.abort(), REQUEST_TIMEOUT_MS);
    try {
      // A plain-text POST is a "simple" request: no CORS preflight.
      const reply = await fetch(config.wakeUrl, {
        method: "POST",
        body: "",
        cache: "no-store",
        signal: abort.signal,
      });
      const state = await reply.json();
      if (state.app) {
        enterGame();
        return;
      }
      if (state.vm === "running" && !runningAt) {
        runningAt = Date.now();
      }
      render(runningAt ? PHASES.starting : PHASES.waking);
    } catch {
      // The Function may be cold or briefly unreachable: keep asking.
      render();
    } finally {
      window.clearTimeout(timer);
    }
    pollTimer = window.setTimeout(poll, POLL_MS);
  }

  // With reduced motion the bar moves only when a poll returns.
  function tick() {
    if (!ready && failed.hidden) {
      if (!reducedMotion.matches) {
        render();
      }
      window.requestAnimationFrame(tick);
    }
  }

  function start() {
    startedAt = Date.now();
    runningAt = 0;
    shown = 0;
    failed.hidden = true;
    render(PHASES.waking);
    poll();
    window.requestAnimationFrame(tick);
  }

  retry.addEventListener("click", start);
  start();
})();
