{#- File: _contract.md
    Description: The stage contract every generated stage follows
        (game-design §2.2). Included by the plan and build prompts.
    Author(s): Tyler Black -#}
## The stage contract

- Every stage asks the player for a complete Python 3.13 program, run like `python main.py`, top to bottom. No required function names, classes, or files. Players write their own `main` and their own loop only if the program needs one.
- The program reads input **only when the stage prompt says so**, with plain `input()`. Never `sys.stdin` loops, never separator lines like `---`.
- A **screen** is everything the program printed since it last asked for input, or before it exited. Exiting after printing is a normal finish.
- Each stage declares an input style, and its prompt must say how input works:
  - `none`: the program reads no input. It prints, then ends.
  - `lines`: each `input()` waits for one typed line (at most 64 characters), like a person pressing Enter.
  - `keys`: a real-time game. Each `input()` gets the keys pressed since the last call (possibly several characters, or an empty line when none were pressed). In the browser, Run plays a `keys` stage at {{ keys_turns_per_second }} turns per second, so design it for a human at that speed: anything that moves on its own moves at most one cell per turn, and the board is small enough to see.
- Each stage extends the previous one: the player starts from their own passing program and adds the new feature. Later stages may change an earlier rule only in plain words.
- There is no starter code. Stage 1 starts from an empty editor.
