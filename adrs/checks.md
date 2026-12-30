# Checks

Scope: `tests/`, `holdout/`, `pyproject.toml`, `FORBIDDEN.md`, `Makefile`, `docs/walkthrough/`

The checks are Python tests that start the built program from outside. They say where each expected answer comes from, so a reader can tell a comparison with a real program from a rule we made up ourselves.

## A check drives the built program from outside

Each check runs `target/release/kb` in a folder of its own, with its own `HOME`, config and git identity, and looks at what it prints and leaves on disk. The fixtures are `Kb` in `tests/conftest.py` and `Box` in `holdout/refs.py`. The browser runs in a pseudo-terminal, `tests/term.py`, which waits for one whole frame after each key. There are no unit tests in the Rust source. One hook of the checks is in the program: with `KB_PAUSE=NAME=FILE` set, a write waits at the place NAME, while it holds its lock, until FILE is gone, so that a check can kill it there or act meanwhile.

Why: a test that is not Rust cannot reach inside the program, so it can only check what a user would see. The named environment keeps the settings of whoever runs the checks out of them.

## Every check names its source of truth

One mark each: `live` for a real program run beside `kb`, `recorded` for real data, `spec` for a published text, `rule` for only our own rule. A check without exactly one fails the run. The last line of a run counts the passes by source. `tests/sources.py` does this for `tests/`, and `holdout/conftest.py` for `holdout/`.

Why: a check against our own rule proves only that the program does what we wrote down. The count shows how much rests on more than that.

## The references

| Answer | Comes from |
|---|---|
| broken links | lychee, run live |
| search | ripgrep, run live |
| versions, history, what a write left | git |
| import and export | Joplin's terminal client on throwaway profiles, through `tests/joplin_ref.py` |
| editing | Neovim without settings |
| orphans and titles | the list that zk's own tests record, on zk's sample notebook |
| which link is a link | CommonMark, GitHub Flavored Markdown and RFC 3986, by hand |

Letter case of links, raw HTML, grades, the log and everything the browser draws rest on our own rule.

## A reference that is absent is never a pass

A check whose reference is not there is counted as not run, with the reason, and never as passed. Joplin's client is looked for in `~/.joplin-bin/bin/joplin` or where `JOPLIN_CLIENT` says. Some checks read a real base, the folder in git that `KB_REAL_BASE` names, and there is no default. Three checks read zk's sample notebook, which the first run fetches into `./tmp`, since it is GPL and is not kept here.

Why: a green run on a machine without the references would otherwise claim what it did not check.

## Joplin runs only through the wrapper

`tests/joplin_ref.py` starts the client with a profile inside a folder named `tmp`, its own `HOME`, no keychain and no location lookup, and refuses any other folder. Nothing else starts `joplin`.

Why: the client by its bare name would open the real profile of whoever runs the checks.

## Holdout checks are written apart from the code

`holdout/` has the same form and its own `make holdout`. Its checks are written from the intents and the design, by somebody who does not build the feature, before it is built. Whoever builds a feature does not read or edit that folder.

Why: the builder's own checks share the builder's blind spots.

## One command runs them all

`make test-all` runs each file of `tests/` and `holdout/` as a part, `JOBS` of them side by side, and those that measure seconds last and alone. With it a missing reference is red, except for a real base. `tests/total.py` adds up the parts, counts the checks again by itself, and ends red if a part failed, never ended or holds no check, or if the two counts differ. What is not in it stands with its reason in the `Makefile`.

Why: a run in parts could lose one of them and still look green.

## No check is weakened to pass

A check that fails stays as it is until the program or the reason is understood. A check that turns out to be wrong is corrected in a commit that says why.

## FORBIDDEN.md is enforced by make lint

The `forbidden` target of the `Makefile` reads the names in the first column of `FORBIDDEN.md` and fails if one is a crate in `Cargo.lock` or a program that `src/` names.

Why: the reference programs must stay references. If `kb` used ripgrep for search, comparing it with ripgrep would prove nothing.

## The pictures are program output

`docs/walkthrough/render.py` runs the built `kb` in the pseudo-terminal of the checks, on the demo bases that `docs/walkthrough/demo.sh` makes in `tmp/demo`, and writes the cells of each screen as SVG. The two films in `docs/` are made the same way, one screen after each key or command. Only `docs/walkthrough/00-architecture.svg` is a drawing.

Why: a picture that is typed by hand can show what the program does not do.
