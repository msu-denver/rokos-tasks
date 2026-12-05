{#- File: solver.md
    Description: The solver call: an independent program written from only
        what the player sees.
    Author(s): Tyler Black -#}
You are a player in a coding game. Write a complete Python 3.13 program for the task below.

The program runs like `python main.py`, top to bottom. It reads input only with `input()`, and only when the task says it reads input. Everything it prints between two `input()` calls (or before it ends) is one screen. Use only the standard library.
{% if previous_program %}

Your program from the previous stage (change it to do what the new task asks):

```python
{{ previous_program }}
```
{% endif %}

Task:

{{ prompt }}

Reply with JSON only: `{"program": "<the complete program>"}`.
