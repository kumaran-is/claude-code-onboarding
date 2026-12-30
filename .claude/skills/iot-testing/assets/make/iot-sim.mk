.PHONY: iot-sim-setup iot-sim-test iot-sim-run
# The first run creates uv.lock. Commit it; later runs refuse a stale lock.
IOT_SIM_LOCKED = $(if $(wildcard $(IOT_SIM_DIR)/uv.lock),--locked,)
iot-sim-setup:
	cd $(IOT_SIM_DIR) && uv sync $(IOT_SIM_LOCKED)
iot-sim-test: iot-sim-setup
	cd $(IOT_SIM_DIR) && uv run --no-sync ruff check .
	cd $(IOT_SIM_DIR) && uv run --no-sync ruff format --check .
	cd $(IOT_SIM_DIR) && uv run --no-sync mypy src tests
	cd $(IOT_SIM_DIR) && uv run --no-sync pytest -q
iot-sim-run: iot-sim-setup
	cd $(IOT_SIM_DIR) && uv run --no-sync python -m iot_virtual_device --scenario $(or $(SCENARIO),nominal)
