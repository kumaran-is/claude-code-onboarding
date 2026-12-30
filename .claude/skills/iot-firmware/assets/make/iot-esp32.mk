IOT_FIRMWARE_DIR ?= firmware/esp32

.PHONY: iot-esp32-test iot-esp32-build iot-esp32-emulate
iot-esp32-test:
	python3 $(IOT_FIRMWARE_DIR)/tools/firmware_test.py host

iot-esp32-build:
	python3 $(IOT_FIRMWARE_DIR)/tools/firmware_test.py build

iot-esp32-emulate:
	python3 $(IOT_FIRMWARE_DIR)/tools/firmware_test.py emulate

.PHONY: iot-esp32-espemu
iot-esp32-espemu:
	python3 $(IOT_FIRMWARE_DIR)/tools/firmware_test.py espemu
