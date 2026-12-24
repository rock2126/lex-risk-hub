PROTO_DIR=proto
SERVER_DIR=server
PB2_DIR=$(SERVER_DIR)/pb2
GRPCUI_PORT ?= 8080

PROTO_FILES = \
	$(PROTO_DIR)/common.proto \
	$(PROTO_DIR)/admin.proto \
	$(PROTO_DIR)/trade.proto \
	$(PROTO_DIR)/balance.proto \
	$(PROTO_DIR)/batch_trade.proto \
	$(PROTO_DIR)/query.proto \
	$(PROTO_DIR)/quotes.proto \
	$(PROTO_DIR)/notification.proto \
	$(PROTO_DIR)/monitoring.proto \
	$(PROTO_DIR)/config.proto \
	$(PROTO_DIR)/reports.proto \
	$(PROTO_DIR)/mt5_service.proto

.PHONY: api run run-wine check clean grpcui

api:
	@echo "Generating gRPC Python code from proto files..."
	@mkdir -p $(PB2_DIR)
	python3 -m grpc_tools.protoc \
		-I=$(PROTO_DIR) \
		--python_out=$(PB2_DIR) \
		--grpc_python_out=$(PB2_DIR) \
		--pyi_out=$(PB2_DIR) \
		$(PROTO_FILES)
	@echo "Fixing import paths in generated pb2 files..."
	@cd $(PB2_DIR) && for f in *.py; do \
		sed -i '' 's/^import \([a-z_]*\)_pb2 as/from pb2 import \1_pb2 as/' "$$f"; \
	done
	@echo "Generating pb2/__init__.py..."
	@echo "# pb2 模块统一导出" > $(PB2_DIR)/__init__.py
	@echo "from .common_pb2 import *" >> $(PB2_DIR)/__init__.py
	@echo "from .admin_pb2 import *" >> $(PB2_DIR)/__init__.py
	@echo "from .trade_pb2 import *" >> $(PB2_DIR)/__init__.py
	@echo "from .balance_pb2 import *" >> $(PB2_DIR)/__init__.py
	@echo "from .batch_trade_pb2 import *" >> $(PB2_DIR)/__init__.py
	@echo "from .query_pb2 import *" >> $(PB2_DIR)/__init__.py
	@echo "from .quotes_pb2 import *" >> $(PB2_DIR)/__init__.py
	@echo "from .notification_pb2 import *" >> $(PB2_DIR)/__init__.py
	@echo "from .monitoring_pb2 import *" >> $(PB2_DIR)/__init__.py
	@echo "from .config_pb2 import *" >> $(PB2_DIR)/__init__.py
	@echo "from .reports_pb2 import *" >> $(PB2_DIR)/__init__.py
	@echo "from .mt5_service_pb2 import DESCRIPTOR" >> $(PB2_DIR)/__init__.py
	@echo "from . import mt5_service_pb2_grpc" >> $(PB2_DIR)/__init__.py
	@echo "gRPC code generation complete. Output: $(PB2_DIR)/"

run:
	@echo "Starting gRPC server..."
	python3 $(SERVER_DIR)/server.py

run-wine:
	@./run-wine.sh

check:
	uv lock --check
	uvx ruff@0.17.8 check server --exclude 'server/pb2' --select F,B006,B012,B023,E722,E741
	.venv/bin/python -m pytest -q tests/unit

grpcui:
	@echo "Starting grpcui on http://127.0.0.1:$(GRPCUI_PORT) ..."
	docker run --rm -it \
		-p $(GRPCUI_PORT):$(GRPCUI_PORT) \
		fullstorydev/grpcui \
		-bind 0.0.0.0 \
		-port $(GRPCUI_PORT) \
		-plaintext \
		host.docker.internal:50051

clean:
	@echo "Cleaning generated files..."
	rm -rf $(PB2_DIR)/*.py $(PB2_DIR)/*.pyi
	@touch $(PB2_DIR)/__init__.py
	@echo "Clean complete."

DOCKER_BUILD_PROXY := http://host.docker.internal:7890
IMAGE_NAME ?= python-mt5-connect

docker-build:
	docker build --platform linux/amd64 \
		--build-arg http_proxy=$(DOCKER_BUILD_PROXY) \
		--build-arg https_proxy=$(DOCKER_BUILD_PROXY) \
		$(if $(nocache),--no-cache,) \
		-t $(IMAGE_NAME):latest .

docker-run:
	docker run --platform linux/amd64 --rm -it \
		-p 9001:9001 \
		-p 9090:9090 \
		-e MT5_ACCESS_SERVER=demo01.decode-global.com \
		-e MANAGER_LOGIN \
		-e MANAGER_PASSWORD \
		-e MT5_SERVICE_MODE=all \
		$(IMAGE_NAME):latest

docker-shell:
	docker run --platform linux/amd64 --rm -it \
		$(IMAGE_NAME):latest \
		wine cmd
