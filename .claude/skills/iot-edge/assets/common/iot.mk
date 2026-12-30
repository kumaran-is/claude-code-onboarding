# IoT targets. Folders and the topic prefix live in iot.config.mk; profile targets in make/iot-*.mk.
-include iot.config.mk
export IOT_CONTRACTS_PATH IOT_EDGE_DIR IOT_SIM_DIR IOT_INFRA_DIR IOT_TESTS_DIR IOT_TOPIC_PREFIX
export IOT_CONTRACTS_DIR ?= $(CURDIR)/$(IOT_CONTRACTS_PATH)
include $(wildcard make/iot-*.mk)
