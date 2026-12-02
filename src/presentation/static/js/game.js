/*
File: game.js
Description: Initializes browser gameplay, local Python execution,
    and stage progression after graded submissions.
Author(s): Tyler Black, Richard Hall, Steph Rivera, Cameron Greeson
*/

import {read_stage_data} from "./api.js";
import {init_console} from "./console.js";
import {init_editor} from "./editor.js";
import {init_feed, show_prompt} from "./feed.js";
import {show_lives, show_stage} from "./hud.js";
import {init_run} from "./run_ui.js";
import {init_submit} from "./submit.js";
import {init_timer} from "./timer.js";

const by_test_id = (test_id) =>
  document.querySelector(`[data-testid="${test_id}"]`);

const stage_data = read_stage_data();
const feed = document.querySelector(".game-feed");
init_feed(feed);

const editor_element = document.querySelector(".game-editor");
const editor = init_editor(editor_element, stage_data.checkpoint);
const show_console = init_console(by_test_id("game-console"), editor_element);

const {set_submitting, set_input_style, stop_program} = init_run(
  document.querySelector(".game-editor-panel"),
  () => editor.get_code(),
  show_console,
  stage_data.input_style,
  stage_data.keys_turns_per_second,
);

function apply_run({run, stage, checkpoint, deadline}) {
  if (run.status !== "in_progress") {
    // The server draws the victory or game-over screen for a finished run.
    timer.stop();
    editor.finish();
    window.location.reload();
    return;
  }

  show_lives(by_test_id("game-lives"), run.lives);

  // After a fail the player's code stays put, next to the verdict that
  // explains it (US7 AC6 is [LOW]; we chose this over the checkpoint reset).
  if (stage) {
    show_stage(by_test_id("game-stage-readout"), stage.number);
    show_prompt(feed, stage.prompt);
    editor.open_stage(stage.number, checkpoint);
    set_input_style(stage.input_style);
  }
  timer.start(deadline);
}

const submit = init_submit(
  by_test_id("game-submit"),
  by_test_id("game-verdict"),
  () => ({code: editor.get_code(), stage: editor.stage()}),
  show_console,
  apply_run,
  set_submitting,
);

const timer = init_timer(
  by_test_id("game-timer"),
  by_test_id("game-stage-readout"),
  () => {
    // Time's up: stop a program the player is running, then submit it.
    stop_program();
    submit({auto: true});
  },
);
