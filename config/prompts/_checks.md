{#- File: _checks.md
    Description: The automated quality checks (game-design §4.4) that our
        code runs on every generated stage. Included by the plan, build,
        and retry prompts.
    Author(s): Tyler Black -#}
## How our code tests your stage (you never grade your own work)

Our validator runs these in a sandbox. A stage that fails any of them is sent back to you once with the reason, then the whole campaign is thrown away.

1. The **reference program** passes the check script on 3 separate runs (so randomness in the program must never make a correct program fail).
2. An **independent solver** that sees only the stage prompt (and its own previous program) writes a program, and the check script must pass it. Any rule the prompt doesn't state exactly makes this fail.
3. The **broken program** fails the check script.
4. Stage N's check script **fails Stage N-1's reference program** (the stage must add something new). A check that sends input to a program that already ended fails it, which covers a `none` Stage 1.
5. These junk programs all fail the check script cleanly (without crashing it): an empty program; a program that prints only `?`; one that prints nothing and reads input forever; one that prints `?` before every input; one that echoes every input line.
6. From Stage 2 on, a program that prints one fixed screen (the reference's first screen) before every input fails, and so does one that prints it once and exits. **Stage 1 is exempt**: a first stage may be static, so its check accepts a fixed screen.
7. The reference finishes the whole check in under 1 second (10% of the 10-second limit). Keep checks to a few hundred turns at most.
8. The check script imports nothing and uses only the check-script helper API (`game` and its screens).
9. Screens where one number is replaced by a 5000-digit number must not crash the check script. Before calling `int()` on text from a screen, check `text.isascii() and text.isdecimal() and len(text) <= 6`, and fail the rule if not.
10. The input style must match: a `none` stage's check never sends input and its reference finishes without input; a `lines` or `keys` stage's check sends input.
