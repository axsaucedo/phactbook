.DEFAULT_GOAL := help
.PHONY: help setup build run test test-all part-timed holdout lint forbidden count pictures clean install start serve tests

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
	@[ -z "$(CARGO_TARGET_DIR)" ] || [ "$(CARGO_TARGET_DIR)" -ef target ] || { mkdir -p target/release && cp "$(CARGO_TARGET_DIR)/release/kb" target/release/kb; } # where the checks look for it

run: build ## run kb on throwaway settings in ./tmp, as make run ARGS="bases"
	@mkdir -p tmp/home; [ -f tmp/home/.gitconfig ] || printf '[user]\n\tname = kb trial\n\temail = trial@example.invalid\n' > tmp/home/.gitconfig # HOME moves, so git would not know who commits
	@HOME=$(CURDIR)/tmp/home KB_CONFIG=$(CURDIR)/tmp/config.toml target/release/kb $(ARGS)

test: build ## run the checks against the built program
	@$(PYTEST) --basetemp=tmp/pytest-test tests

holdout: build ## run the checks that the builder never sees
	@if [ -d holdout ]; then $(PYTEST) --basetemp=tmp/pytest-holdout holdout; else echo "holdout/ is not here, so no holdout check ran"; fi

# Every check of tests/ and holdout/: each file is a part, JOBS of them side by side. Those that measure seconds come last and alone: in
# tests/ the ones marked timed, in holdout/ each file that reads a clock. tests/total.py counts all checks again, so none can be left out.
# A missing program makes it red. Not in it:
# - the checks that need KB_REAL_BASE, when it names no real base: there is no default. The last line counts them as not run
# - .github/adrs/001-knowledge-base/research: trials of prototypes from before kb, which don't start kb
# - make pictures: it draws, and has no expected answer. make setup and make clean: they fetch and delete
# 3 checks of tests/test_links.py read zk's sample notebook. Without tmp/zk the first of them fetches it from GitHub.
# The longest files begin first, or the last of them would run on when all others are done. A file that is not named in LONG still runs.
JOBS ?= 6
CLOCK := $(shell grep -lE 'monotonic|perf_counter|time\.time(_ns)?\b|rusage' holdout/test_*.py 2>/dev/null)
LONG := tests/test_write.py tests/test_joplin.py tests/test_browse.py holdout/test_review.py holdout/test_write_lands.py holdout/test_joplin_import.py
FILES := $(wildcard tests/test_*.py) $(filter-out $(CLOCK),$(wildcard holdout/test_*.py))
TOGETHER := $(filter $(FILES),$(LONG)) $(filter-out $(LONG),$(FILES))

test-all: build ## run every check there is, side by side, and the timed ones last
	@ls holdout/test_*.py >/dev/null || { echo "holdout/ is not here, so not every check can run"; exit 1; }
	@rm -rf tmp/all; mkdir -p tmp/all
	@$(MAKE) -k --no-print-directory -j $(JOBS) $(TOGETHER:%=part/%) || true
	@$(MAKE) -k --no-print-directory -j 1 part-timed $(CLOCK:%=part/%) || true
	@uv run --locked python tests/total.py $(TOGETHER) timed $(CLOCK)

# Exit code 5 says that a file has no check but timed ones.
PART = KB_ALL=1 uv run --locked python -m pytest -o cache_dir=tmp/all/$(1)-cache --basetemp=tmp/all/$(1) --junitxml=tmp/all/$(1).xml -m "$(2)" $(3) \
	>tmp/all/$(1).log 2>&1; c=$$?; [ $$c != 5 ] || c=0; echo $$c >tmp/all/$(1).code; echo "$(1): exit code $$c, $$(tail -1 tmp/all/$(1).log)"; exit $$c

part/%:
	@$(call PART,$(subst /,-,$*),not timed,$*)

part-timed:
	@$(call PART,timed,timed,tests)

# holdout/ is only compiled, since whoever builds does not edit it. ruff looks for mistakes (F and B), not for style, and leaves out:
# - B023, a function that uses the variable of a loop: all 15 here are called in the same turn of the loop
# - PLW1510, a program that is started without check: each of the 16 checks looks at the exit code or at what was printed
# The trials in .github/adrs/001-knowledge-base/research are a record of their time, so nothing here reads them.
lint: forbidden ## formatting, compiler warnings, mistakes in Python and shell, and the forbidden list
	cargo fmt --check
	cargo clippy --release --locked --all-targets -j 2 -- -D warnings
	uv run --locked python -m compileall -q tests holdout docs
	@if command -v ruff >/dev/null; then ruff check --isolated --no-cache --select F,B --ignore B023 tests docs; else echo "ruff is not here, so Python is only compiled"; fi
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
	rm -rf tmp/pytest-test tmp/pytest-holdout tmp/pytest-cache tmp/all tmp/demo

# A commit that touches two kinds counts in both. Lock files count as commits but not as lines, since nobody writes them.
count: ## commits and changed lines, as product, checks and records
	@git log --no-renames --numstat --format=tformat:@ | awk -F '\t' ' \
	  function kind(p) { return p ~ /^(tests|holdout)\// || p ~ /^(pyproject.toml|uv.lock)$$/ ? "checks" : \
	    p ~ /^src\// || p ~ /^(Cargo.toml|Cargo.lock|Makefile)$$/ ? "product" : "records" } \
	  /^@/ { c++; next } \
	  NF == 3 { k = kind($$3); if (seen[k] != c) { seen[k] = c; commits[k]++ } if ($$3 !~ /\.lock$$/) lines[k] += $$1 + $$2 } \
	  END { split("product checks records", o, " "); for (i = 1; i <= 3; i++) printf "%-8s %4d commits %7d changed lines\n", o[i], commits[o[i]], lines[o[i]] }'
