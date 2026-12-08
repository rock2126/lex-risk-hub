SHELL := /bin/sh
.DEFAULT_GOAL := help

MAVEN ?= mvn
NPM ?= npm
PYTHON ?= python3
ENV_FILE ?=

BACKEND_POM := backend/pom.xml
FRONTEND_DIR := frontend

.PHONY: help build build-backend build-frontend test verify deploy

help:
	@printf '%s\n' \
	  'make build           Build backend and frontend locally' \
	  'make build-backend   Package backend and run its tests' \
	  'make build-frontend  Install frontend dependencies and build' \
	  'make test            Run backend tests' \
	  'make verify          Run the full integration checks' \
	  'make deploy          Build and deploy with Docker Compose' \
	  'make deploy ENV_FILE=/path/to/.env.live'

build: build-backend build-frontend

build-backend:
	$(MAVEN) -B -f $(BACKEND_POM) package

build-frontend:
	$(NPM) ci --prefix $(FRONTEND_DIR)
	$(NPM) run build --prefix $(FRONTEND_DIR)

test:
	$(MAVEN) -f $(BACKEND_POM) test

verify:
	$(PYTHON) tools/verify.py

deploy:
	$(PYTHON) tools/deploy.py $(if $(ENV_FILE),--env-file "$(ENV_FILE)")
