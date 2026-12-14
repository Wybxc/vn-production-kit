# Activate the Python environment first. Run npm ci and install requirements-dev.txt
# before make format. The Node runtime helpers themselves use only built-in modules.
PYTHON ?= python3
OBJCXX := xcrun clang++
FLAGS := -std=c++17 -O2 -fobjc-arc -Wall -Wextra -framework Foundation
METAL := -framework Metal

.PHONY: demo metal
demo:
	$(PYTHON) -m vnkit demo build/demo

.PHONY: apple-check score-check
apple-check:
	@test "$$(uname -s)" = Darwin || { echo 'Metal and AVAudioUnitSampler require macOS. Use make demo for a CPU render.' >&2; exit 1; }
	@xcrun --find clang++ >/dev/null || { echo 'Select the Apple developer tools first.' >&2; exit 1; }

score-check:
	@pkg-config --exists libpng x264 || { echo 'Install pkg-config and the libpng and x264 headers.' >&2; exit 1; }

metal: build/stage build/mesh

build:
	mkdir -p $@

# Both Metal executables compile their shaders on the local device at startup.
build/stage: native/stage.mm native/gpu.hpp | apple-check build
	$(OBJCXX) $(FLAGS) $(METAL) $< -o $@

.PHONY: sampler
sampler: build/sampler

build/sampler: native/sampler.mm | apple-check build
	$(OBJCXX) $(FLAGS) -framework AVFoundation $< -o $@

build/mesh: native/mesh.mm native/gpu.hpp | apple-check build
	$(OBJCXX) $(FLAGS) $(METAL) $< -o $@

.PHONY: score
score: build/score

# The score worker requires pkg-config, libpng and the x264 development headers.
build/score: native/score.cpp | score-check build
	$(CXX) -std=c++17 -O3 -Wall -Wextra $< $$(pkg-config --cflags --libs libpng x264) -o $@

RUFF ?= ruff
CLANG_FORMAT ?= clang-format
PRETTIER := ./node_modules/.bin/prettier
NATIVE := $(wildcard native/*.mm native/*.hpp native/*.cpp vnkit/shaders/*.metal)
TEXT := "live2d/*.cjs" "scripts/*.cjs" "*.md" "references/*.md" package.json .prettierrc.json
.PHONY: format format-check

format:
	$(RUFF) format vnkit scripts
	$(RUFF) check --fix vnkit scripts
	$(CLANG_FORMAT) -style=file -i $(NATIVE)
	$(PRETTIER) --write --no-error-on-unmatched-pattern $(TEXT)

format-check:
	$(RUFF) check vnkit scripts
	$(RUFF) format --check vnkit scripts
	$(CLANG_FORMAT) -style=file --dry-run --Werror $(NATIVE)
	$(PRETTIER) --check --no-error-on-unmatched-pattern $(TEXT)
