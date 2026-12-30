.DEFAULT_GOAL := help
.PHONY: help setup build run test holdout lint forbidden count pictures clean install start serve tests

install: setup
start serve: run
tests: test

# pytest makes its folder ./tmp/pytest, but not ./tmp itself
PYTEST := mkdir -p tmp && uv run --locked python -m pytest
LOCK ?= Cargo.lock
SRC ?= src

help: ## list the targets
	@grep -E '^[a-zA-Z_-]+:.*## ' $(MAKEFILE_LIST) | awk -F ':.*## ' '{printf "  %-12s %s\n", $$1, $$2}'

setup: ## fetch the crates and the Python packages of the checks
	cargo fetch --locked
	uv sync --locked

build: ## build the release program, target/release/kb
	cargo build --release --locked -j 2
	@[ -z "$(CARGO_TARGET_DIR)" ] || { mkdir -p target/release && cp "$(CARGO_TARGET_DIR)/release/kb" target/release/kb; } # where the checks look for it

run: build ## run kb on throwaway settings in ./tmp, as make run ARGS="bases"
	@mkdir -p tmp/home; [ -f tmp/home/.gitconfig ] || printf '[user]\n\tname = kb trial\n\temail = trial@example.invalid\n' > tmp/home/.gitconfig # HOME moves, so git would not know who commits
	@HOME=$(CURDIR)/tmp/home KB_CONFIG=$(CURDIR)/tmp/config.toml target/release/kb $(ARGS)

test: build ## run the checks against the built program
	@$(PYTEST) --basetemp=tmp/pytest-test tests

holdout: build ## run the checks that the builder never sees
	@if [ -d holdout ]; then $(PYTEST) --basetemp=tmp/pytest-holdout holdout; else echo "holdout/ is not here, so no holdout check ran"; fi

# holdout/ is only compiled, since whoever builds does not edit it. FORBIDDEN.md is checked first.
lint: forbidden ## formatting, compiler warnings, mistakes in Python and shell, and the forbidden list
	cargo fmt --check
	cargo clippy --release --locked --all-targets -j 2 -- -D warnings
	uv run --locked python -m compileall -q tests holdout docs
	@if command -v ruff >/dev/null; then ruff check --isolated --no-cache --select F tests docs; else echo "ruff is not here, so Python is only compiled"; fi
	sh -n docs/walkthrough/demo.sh
	@if command -v shellcheck >/dev/null; then shellcheck docs/walkthrough/demo.sh; else echo "shellcheck is not here, so shell is only read by sh -n"; fi

forbidden: # a name of FORBIDDEN.md may not be a crate, nor a program that the source names
	@names=$$(sed -n 's/^| `\([^`]*\)`.*/\1/p' FORBIDDEN.md); \
	[ -n "$$names" ] || { echo "FORBIDDEN.md lists nothing"; exit 1; }; \
	for n in $$names; do \
	  if grep -Fxq "name = \"$$n\"" $(LOCK) || grep -rnE "\"([^\"]*/)?$$n\"" $(SRC); then echo "forbidden: $$n"; exit 1; fi; \
	done; echo "forbidden list: none of $$(echo $$names | wc -w | tr -d ' ') names is used"

pictures: build ## draw the pictures of WALKTHROUGH.md and the films of the README again
	uv run --locked python docs/walkthrough/render.py

clean: ## remove what was built and what the checks left in ./tmp, but not the settings of make run
	cargo clean
	rm -rf tmp/pytest-test tmp/pytest-holdout tmp/pytest-cache tmp/demo

# A commit that touches two kinds counts in both. Lock files count as commits but not as lines, since nobody writes them.
count: ## commits and changed lines, as product, checks and records
	@git log --no-renames --numstat --format=tformat:@ | awk -F '\t' ' \
	  function kind(p) { return p ~ /^(tests|holdout)\// || p ~ /^(pyproject.toml|uv.lock)$$/ ? "checks" : \
	    p ~ /^src\// || p ~ /^(Cargo.toml|Cargo.lock|Makefile)$$/ ? "product" : "records" } \
	  /^@/ { c++; next } \
	  NF == 3 { k = kind($$3); if (seen[k] != c) { seen[k] = c; commits[k]++ } if ($$3 !~ /\.lock$$/) lines[k] += $$1 + $$2 } \
	  END { split("product checks records", o, " "); for (i = 1; i <= 3; i++) printf "%-8s %4d commits %7d changed lines\n", o[i], commits[o[i]], lines[o[i]] }'
