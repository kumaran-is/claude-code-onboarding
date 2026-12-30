.PHONY: iot-edge-setup iot-edge-test iot-edge-run
# The first run creates uv.lock. Commit it; later runs refuse a stale lock.
IOT_EDGE_LOCKED = $(if $(wildcard $(IOT_EDGE_DIR)/uv.lock),--locked,)
iot-edge-setup:
	cd $(IOT_EDGE_DIR) && uv sync $(IOT_EDGE_LOCKED)
iot-edge-test: iot-edge-setup
	cd $(IOT_EDGE_DIR) && uv run --no-sync ruff check .
	cd $(IOT_EDGE_DIR) && uv run --no-sync ruff format --check .
	cd $(IOT_EDGE_DIR) && uv run --no-sync mypy src tests
	cd $(IOT_EDGE_DIR) && uv run --no-sync pytest -q
iot-edge-run: iot-edge-setup
	cd $(IOT_EDGE_DIR) && uv run --no-sync python -m iot_edge_gateway
