{#- File: _check_api.md
    Description: The check-script helper API and its rules. Included by the
        build and retry prompts.
    Author(s): Tyler Black -#}
## Writing a check script

A check script defines `def check(game):` (one parameter) and plays the player's program through `game`:

- `game.screen()` returns the current screen: everything printed before the first input request (before any `send`), or after the last one.
- `game.send(line)` types one input line (a string with no newline, at most 64 characters, `""` for an empty line) and returns the next screen. Sending to a program that has already ended fails the player.
- `game.finished` is `True` once the program has exited.
- `game.check(condition, rule)` fails the player with `rule` unless `condition` is true. `game.fail(rule)` fails with `rule`.
- A screen is a `str` with two helpers: `screen.rows` (its lines; an empty screen has no rows) and `screen.find(char)` (a list of `(row, column)` for every `char`). The `Screen` class itself is not available by name, so if you slice rows into a list, write your own small `find` for that list.

Rules:
- No `import`. Do not use `open`, `eval`, `exec`, `compile`, `getattr`, `setattr`, `delattr`, `globals`, `locals`, `vars`, `input`, `breakpoint`, or any name that starts with `__`. Stay under 32 KB.
- The check stops at the first broken rule. The `rule` text is shown to the player, so write it as a short, plain restatement of the prompt ("Pressing q must move only the left paddle up one row."), never as code or a hint at the answer.
- Test behaviour, never one exact layout the prompt doesn't fix. Anything the prompt leaves to the player (where something starts, a random serve, its speed) must be read from the screen and tracked, not assumed.
- Model the expected state yourself and compare it with each screen. When the program is random (for example where food appears), read the random part from the screen and steer from there.
- A check plays the program once, so it can only see one way a game ends, and a program that reads one input and exits can only be tested with one input. Prefer stage designs that keep reading input, so one run can test every rule (every reply, every edge case). Test one ending per stage and leave other endings to other stages.
- Never require something the prompt doesn't say. The solver will follow the prompt, not your check.
