# Code-to-Cartoon

**Watch Python code run, one step at a time.** Paste a program, press Run, and a little robot
narrates each step in plain English while you see the variables change, the call stack grow and
shrink, and the output appear.

![Recursion: the call stack growing](docs/screenshot.png)

Made for learning (and teaching) how code really executes: recursion, loops, sorting, objects,
and what a crash looks like from the inside.

![A crash, explained](docs/screenshot-bug.png)

## Features

- **Step through any program**: play, pause, step forward and back, scrub with a slider, adjust speed
  (keyboard: Left / Right arrows, Space)
- **Narrated by a mascot** in plain English ("Calling factorial(n=3)", "n changed from 3 to 2")
- **Live call stack**: every function call gets its own box with its own variables
- **Variables drawn as boxes**: lists as indexed cells, dicts as key-to-value rows, objects with their fields; whatever just changed pops and glows
- **Error scenes**: shows exactly where a crash happens and how it travels up the stack
- **Download as a standalone page**: share an animated explanation as one `.html` file that works offline, with no server
- **Zero dependencies**: only Python 3.8+ (standard library)

## Run it

```bash
git clone https://github.com/alurisiva57475/code-cartoon.git
cd code-cartoon
python -m code_cartoon
```

Your browser opens at `http://127.0.0.1:8000`. Pick an example from the dropdown or paste your
own code, then press **Run & explain** (or Ctrl+Enter). Press Ctrl+C in the terminal to stop.

### Turn a .py file into a shareable page

```bash
python -m code_cartoon examples/factorial.py            # writes examples/factorial.html
python -m code_cartoon examples/binary_search.py --open # and opens it in your browser
```

Ready-made pages are in [`examples/`](examples/); double-click any `.html` there.

## How it works

```
 your code ──► tracer.py (separate process, sys.settrace) ──► list of steps (JSON)
                                                                    │
 browser page ◄── server.py (local HTTP, 127.0.0.1) ◄───────────────┘
 draws mascot, stack, variables, output
```

1. **Tracing.** [`tracer.py`](code_cartoon/tracer.py) runs your code under Python's
   `sys.settrace` hook. Python calls the hook on every `call`, `line`, `return` and `exception`;
   at each one the tracer snapshots the call stack and every variable (shortened and made
   JSON-safe), plus anything printed since the last step.
2. **A separate process.** The tracer runs as `python -I tracer.py` with a time limit, so an
   endless loop or a crash can't freeze the web page. Runs are cut off after 1,500 steps.
3. **The page.** [`page.html`](code_cartoon/page.html) is plain HTML/CSS/JavaScript. It turns each
   snapshot into boxes, compares it with the previous step to find what changed, and writes the
   narration.
4. **Python Tutor model.** Each step shows the state *before* the highlighted line runs, so
   "what just changed" is the result of the previous line.

## Safety

This is a teaching tool, **not a security sandbox**. Only run code you wrote or trust.
Accidents are limited: imports are restricted to a safe list (`math`, `random`, `collections`,
`itertools`, `re`, `json`, ...), `open`, `eval`, `exec` and `input` are removed, runs have
time/memory limits, and the server only listens on your own computer, validates the Host and
Origin headers, and caps request sizes.

## Project layout

```
code_cartoon/
  tracer.py   # the heart: sys.settrace recorder (self-contained, runs as its own process)
  engine.py   # starts the tracer process with a timeout
  server.py   # local web server + standalone-page export
  cli.py      # `python -m code_cartoon [file.py]`
  page.html   # the whole front end
tests/        # 32 tests: tracer, safety limits, server, CLI
examples/     # sample programs and their generated pages
```

## Tests

```bash
python -m unittest discover -s tests -t . -v
```

## Ideas to extend it

- Show object identity (two names pointing at the same list) with arrows
- Heap view for mutable objects, separate from the stack
- Support `input()` by letting the user type the inputs first
- Highlight the exact expression being evaluated, not just the line
- Export the animation as a GIF or video

## What I learned

- How debuggers work: `sys.settrace` and the call / line / return / exception events
- Why untrusted-ish code should run in a separate process with limits
- Turning arbitrary Python values into safe, bounded JSON (cycles, huge lists, objects)
- Building a front end with no framework: DOM updates, CSS animations, state diffing

## License

MIT
