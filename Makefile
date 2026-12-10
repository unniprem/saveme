# SaveMe: run `make` to list the commands.
#
# The "Use SaveMe" commands wrap Docker Compose. Without make (on Windows, say), run the
# `docker compose` command the README lists next to each one.
# Works with the GNU make 3.81 that macOS ships, and with newer ones.

DOCKER  ?= docker
COMPOSE ?= $(DOCKER) compose
SERVICE := saveme
IMAGE   := saveme:local
PYTHON  ?= python3
VENV    := .venv

# Seconds to wait for SaveMe to report healthy after it starts. It's usually ready in a few.
WAIT_SECONDS ?= 60

# Shell snippet: set $url to the address Compose published SaveMe on, or stop if it isn't
# running. The port comes from SAVEME_PORT in .env, so ask Compose rather than guess.
FIND_URL = addr=$$($(COMPOSE) port $(SERVICE) 8000 2>/dev/null); \
	if [ -z "$$addr" ]; then echo "SaveMe isn't running. Start it with: make start"; exit 1; fi; \
	url="http://localhost:$$(printf '%s' "$$addr" | sed 's/.*://')"

# Shell snippet, after FIND_URL: stop if something other than SaveMe answers there. On macOS,
# Docker Desktop can publish a port another program already listens on, and that program
# then gets the requests. Skipped when curl isn't installed.
CHECK_URL = if command -v curl >/dev/null 2>&1; then \
	port=$$(printf '%s' "$$url" | sed 's/.*://'); \
	health=$$(curl -s --noproxy '*' --max-time 5 "http://127.0.0.1:$$port/health" 2>/dev/null); \
	if [ "$$health" != '{"status":"ok"}' ]; then \
		echo ""; \
		echo "SaveMe started, but another program answers on port $$port, so your browser would reach that instead."; \
		echo "Run 'make env', set SAVEME_PORT in .env to a free port (such as 8080), then 'make start'."; \
		exit 1; fi; fi

# Shell snippet: what to try when SaveMe didn't come up. A bad setting leaves SaveMe running
# but unhealthy, and its /health names the setting, so show that when it's there.
START_FAILED = { echo ""; \
	addr=$$($(COMPOSE) port $(SERVICE) 8000 2>/dev/null); problem=""; \
	if [ -n "$$addr" ] && command -v curl >/dev/null 2>&1; then \
		problem=$$(curl -s --noproxy '*' --max-time 5 \
			"http://127.0.0.1:$$(printf '%s' "$$addr" | sed 's/.*://')/health" 2>/dev/null | \
			sed -n 's/.*"code":"config_error","message":"\([^"]*\)".*/\1/p'); fi; \
	if [ -n "$$problem" ]; then \
		echo "SaveMe is running, but a setting is wrong: $$problem"; \
		echo "Fix it in .env, then run: make restart"; \
	else \
		echo "SaveMe didn't start. What to try:"; \
		echo "  - 'port is already allocated' or 'address already in use': another program has the port."; \
		echo "    Run 'make env', set SAVEME_PORT in .env to a free port (such as 8080), then 'make start'."; \
		echo "  - Anything else: 'make logs' shows SaveMe's log."; \
	fi; \
	exit 1; }

.DEFAULT_GOAL := help
.PHONY: help start stop restart status open logs env update uninstall check \
	dev-setup dev test test-network smoke ffmpeg-check

help: ## List these commands
	@echo "SaveMe: a private, self-hosted media downloader."
	@awk 'BEGIN { FS = ":.*## " } \
		/^##@/ { printf "\n%s\n", substr($$0, 5) } \
		/^[a-z][a-z-]*:.*## / { printf "  make %-14s %s\n", $$1, $$2 }' $(MAKEFILE_LIST)
	@echo ""

##@ Use SaveMe (needs Docker)

start: check ## Build SaveMe if needed, start it and print its address
	@$(DOCKER) image inspect $(IMAGE) >/dev/null 2>&1 || \
		echo "First start: building SaveMe. FFmpeg is compiled from source, so this takes a few minutes."
	@$(COMPOSE) up -d --build --wait --wait-timeout $(WAIT_SECONDS) || $(START_FAILED)
	@$(FIND_URL); $(CHECK_URL); echo ""; echo "SaveMe is running at $$url"

stop: ## Stop SaveMe (start it again with make start)
	$(COMPOSE) stop

restart: check ## Restart SaveMe, picking up changes to .env
	@$(COMPOSE) up -d --force-recreate --wait --wait-timeout $(WAIT_SECONDS) || $(START_FAILED)
	@$(FIND_URL); $(CHECK_URL); echo ""; echo "SaveMe is running at $$url"

status: ## Show whether SaveMe is running, and its address
	$(COMPOSE) ps $(SERVICE)
	@addr=$$($(COMPOSE) port $(SERVICE) 8000 2>/dev/null); \
	if [ -n "$$addr" ]; then echo "Address: http://localhost:$$(printf '%s' "$$addr" | sed 's/.*://')"; \
	else echo "SaveMe isn't running. Start it with: make start"; fi

open: ## Open SaveMe in your browser
	@$(FIND_URL); \
	case "$$(uname -s)" in \
		Darwin) open "$$url" ;; \
		*) if command -v xdg-open >/dev/null 2>&1; then xdg-open "$$url" >/dev/null 2>&1; \
		   else echo "Open $$url in your browser."; fi ;; \
	esac

logs: ## Follow SaveMe's log (Ctrl+C stops following, not SaveMe)
	$(COMPOSE) logs -f --tail 100 $(SERVICE)

env: ## Create .env from .env.example, to change settings
	@if [ -f .env ]; then echo ".env already exists. Edit it, then run: make restart"; \
	else cp .env.example .env && echo "Created .env. Edit it, then run: make restart"; fi

update: check ## Get the latest SaveMe code and rebuild
	@git rev-parse --git-dir >/dev/null 2>&1 || { \
		echo "This folder isn't a git clone, so make update can't fetch new code."; \
		echo "Download the latest SaveMe, then run make start in its folder."; exit 1; }
	git pull --ff-only
	@$(COMPOSE) up -d --build --force-recreate --wait --wait-timeout $(WAIT_SECONDS) || $(START_FAILED)
	@$(FIND_URL); $(CHECK_URL); echo ""; echo "SaveMe is up to date and running at $$url"

uninstall: ## Remove SaveMe's container and image (this folder stays)
	$(COMPOSE) down --rmi all --remove-orphans
	@echo ""
	@echo "SaveMe's container and image are removed. Delete this folder to finish."

check: ## Check that Docker is installed, running and new enough
	@command -v docker >/dev/null 2>&1 || { \
		echo "Docker isn't installed. Get Docker Desktop (macOS, Windows) or Docker Engine (Linux):"; \
		echo "  https://docs.docker.com/get-docker/"; exit 1; }
	@$(DOCKER) info >/dev/null 2>&1 || { \
		echo "Docker is installed but SaveMe can't reach it."; \
		echo "  - macOS or Windows: start Docker Desktop and wait until it says it's running."; \
		echo "  - Linux: start it (sudo systemctl start docker), and if it's running, let your"; \
		echo "    user use it (https://docs.docker.com/engine/install/linux-postinstall/)."; \
		exit 1; }
	@$(COMPOSE) version >/dev/null 2>&1 || { \
		echo "Docker Compose v2 is missing. Install the Compose plugin:"; \
		echo "  https://docs.docker.com/compose/install/"; exit 1; }
	@v=$$($(DOCKER) version --format '{{.Server.Version}}' 2>/dev/null); major=$${v%%.*}; \
	case "$$major" in \
		''|*[!0-9]*) ;; \
		*) [ "$$major" -ge 25 ] || { echo "Docker Engine $$v is too old: SaveMe needs 25 or newer."; exit 1; } ;; \
	esac; \
	echo "Docker $$v is installed and running."

##@ Develop (without Docker: needs Python 3.12+, ffmpeg, ffprobe, deno and curl)

dev-setup: $(VENV)/.installed static/dist/styles.css ## Create .venv with the dev packages and build the CSS

$(VENV)/.installed: requirements-dev.txt
	@$(PYTHON) -c 'import sys; sys.exit(sys.version_info < (3, 12))' 2>/dev/null || { \
		echo "SaveMe needs Python 3.12 or newer, and '$(PYTHON)' isn't. Name one that is:"; \
		echo "  make dev-setup PYTHON=python3.12"; exit 1; }
	$(PYTHON) -m venv $(VENV)
	$(VENV)/bin/pip install -r requirements-dev.txt
	@touch $@

static/dist/styles.css: static/src/input.css $(wildcard static/*.html static/*.js)
	scripts/build-css.sh

dev: dev-setup ## Run SaveMe without Docker at http://127.0.0.1:8000
	$(VENV)/bin/python -m app

test: $(VENV)/.installed ## Run the offline tests
	$(VENV)/bin/pytest -q

test-network: $(VENV)/.installed ## Run the real-site tests (SaveMe must be running)
	$(VENV)/bin/pytest -m network -v

smoke: check ## Build the image, start it and smoke-test it
	scripts/docker-smoke.sh

ffmpeg-check: check ## Check the minimal FFmpeg build inside the image
	scripts/docker-ffmpeg-check.sh
