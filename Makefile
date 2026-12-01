# One entry point for the everyday commands. Each target calls a script; the host needs Docker, and Node 24 for the editor.
# `make` alone lists them. `bash run.sh` (set up, build and start the image) stays at the top of the repo.

.DEFAULT_GOAL := help
.PHONY: help start test lint audit editor-test editor-lint e2e e2e-editor live load image

help:   ## List the commands
	@grep -E '^[a-z0-9-]+:.*## ' $(MAKEFILE_LIST) | sed 's/:.*## /\t/' | column -t -s "$$(printf '\t')"

start:  ## Make .env, build the image from this checkout and start it (bash run.sh start)
	bash run.sh start

test:   ## Server tests (unit, migrations, black-box) in Docker; pass pytest arguments with ARGS="tests/unit -k hash"
	bash scripts/run-tests.sh $(or $(ARGS),tests) -q

lint:   ## Server: ruff and mypy (strict), in Docker
	bash scripts/lint.sh

audit:  ## Known vulnerabilities in the server's locked dependencies
	bash scripts/audit.sh

editor-test: ## Editor tests (vitest)
	cd web && npx vitest run

editor-lint: ## Editor lint and type check
	cd web && npm run lint && npx tsc -b

e2e:    ## Real-browser flows of the server image with a real QAuth (needs Docker)
	bash e2e/run-server-flows.sh

e2e-editor: ## Real-browser flows of the built editor alone
	bash e2e/run-flows.sh

live:   ## Live check of signing in through a real QAuth
	bash scripts/qauth-integration/run.sh

load:   ## Load test with k6; name a scenario with ARGS="mixed" (login-storm | mixed | share-read | sse)
	bash scripts/load/run.sh $(ARGS)

image:  ## Build the image from this checkout (qubdi/qbase:dev)
	docker build -f server/Dockerfile -t qubdi/qbase:dev .
