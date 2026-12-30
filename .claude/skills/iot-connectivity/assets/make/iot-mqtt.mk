.PHONY: iot-mqtt-up iot-mqtt-down
# One Compose project per checkout path, so two projects on one machine do not replace each other's broker.
# A checksum keeps the folder name itself out of the shell.
IOT_COMPOSE_PROJECT ?= iot-$(shell pwd | cksum | cut -d' ' -f1)-mqtt
iot-mqtt-up:
	bash $(IOT_INFRA_DIR)/scripts/make-credentials.sh
	docker compose -p $(IOT_COMPOSE_PROJECT) -f $(IOT_INFRA_DIR)/compose.yaml up -d --wait --force-recreate
iot-mqtt-down:
	docker compose -p $(IOT_COMPOSE_PROJECT) -f $(IOT_INFRA_DIR)/compose.yaml down -v
