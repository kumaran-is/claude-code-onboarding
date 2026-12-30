/* Samples a SIMULATED sensor, publishes telemetry and keeps each sample until the gateway acknowledges it.
 *
 * One task owns the outbox. The MQTT task only hands acknowledgments to it through a queue.
 * The outbox is in RAM: a reset loses pending samples, and the new boot id makes that gap visible. */
#include <inttypes.h>
#include <stdio.h>
#include <string.h>

#include "cJSON.h"
#include "esp_log.h"
#include "esp_random.h"
#include "esp_timer.h"
#include "freertos/FreeRTOS.h"
#include "freertos/queue.h"
#include "freertos/task.h"
#include "mqtt_client.h"
#include "network.h"
#include "nvs_flash.h"
#include "sdkconfig.h"
#include "telemetry.h"

#ifdef CONFIG_IOT_NETWORK_NONE
static const bool OFFLINE = true; /* readings are printed instead of published */
#else
static const bool OFFLINE = false;
#endif

/* Hard limit on what ESP-MQTT may hold for sending; its default is unlimited. */
#define SEND_QUEUE_LIMIT_BYTES (OUTBOX_CAPACITY * TELEMETRY_JSON_MAX)

typedef struct {
    uint64_t seq;
    bool rejected;
} ack_t;

static const char *TAG = "iot_node";
static QueueHandle_t s_acks;
static volatile bool s_subscribed;
static char s_boot_id[24];
static char s_telemetry_topic[128];
static char s_ack_topic[128];
static esp_mqtt_client_handle_t s_client;

/* Replace with a driver for the real sensor. Every fifth read fails, to exercise the "missing" path. */
static bool sensor_read(uint32_t n, double *value)
{
    *value = 20.0 + (n % 10) * 0.25;
    return n % 5 != 4;
}

static void handle_ack(const char *data, int length)
{
    if (length <= 0 || !ack_payload_acceptable(data, (size_t)length)) {
        ESP_LOGW(TAG, "ignored an acknowledgment that is not a small flat object");
        return;
    }
    cJSON *ack = cJSON_ParseWithLength(data, length);
    const cJSON *boot = cJSON_GetObjectItemCaseSensitive(ack, "boot_id");
    const cJSON *seq = cJSON_GetObjectItemCaseSensitive(ack, "seq");
    const cJSON *status = cJSON_GetObjectItemCaseSensitive(ack, "status");
    /* A "rejected" sample can never be stored, so it is released too, but reported. */
    if (cJSON_IsString(boot) && strcmp(boot->valuestring, s_boot_id) == 0 && cJSON_IsNumber(seq)
        /* 2^53 - 1: the largest integer a JSON number carries exactly */
        && seq->valuedouble >= 0 && seq->valuedouble <= 9007199254740991.0
        && seq->valuedouble == (double)(uint64_t)seq->valuedouble && cJSON_IsString(status)) {
        ack_t message = { .seq = (uint64_t)seq->valuedouble,
                          .rejected = strcmp(status->valuestring, "rejected") == 0 };
        if (message.rejected || strcmp(status->valuestring, "stored") == 0
            || strcmp(status->valuestring, "duplicate") == 0) {
            xQueueSend(s_acks, &message, 0); /* if full, the sample is resent and acknowledged again */
        }
    }
    cJSON_Delete(ack);
}

static void on_mqtt(void *arg, esp_event_base_t base, int32_t id, void *data)
{
    esp_mqtt_event_handle_t event = data;
    switch ((esp_mqtt_event_id_t)id) {
    case MQTT_EVENT_CONNECTED:
        esp_mqtt_client_subscribe_single(event->client, s_ack_topic, 1);
        break;
    case MQTT_EVENT_SUBSCRIBED:
        /* A refused subscription also arrives here. Without it nothing can ever be acknowledged. */
        if (event->error_handle && event->error_handle->error_type == MQTT_ERROR_TYPE_SUBSCRIBE_FAILED) {
            ESP_LOGE(TAG, "the broker refused the acknowledgment subscription: check its topic rules");
        } else {
            s_subscribed = true;
        }
        break;
    case MQTT_EVENT_DISCONNECTED:
        s_subscribed = false;
        break;
    case MQTT_EVENT_DATA:
        /* Acknowledgments are small; a fragmented one is ignored and the sample is resent. */
        if (event->current_data_offset == 0 && event->data_len == event->total_data_len) {
            handle_ack(event->data, event->data_len);
        }
        break;
    default:
        break;
    }
}

static void mqtt_start(void)
{
    snprintf(s_telemetry_topic, sizeof(s_telemetry_topic), "%s/v1/devices/%s/telemetry", CONFIG_IOT_TOPIC_PREFIX,
             CONFIG_IOT_DEVICE_ID);
    snprintf(s_ack_topic, sizeof(s_ack_topic), "%s/v1/devices/%s/ack", CONFIG_IOT_TOPIC_PREFIX, CONFIG_IOT_DEVICE_ID);
    const esp_mqtt_client_config_t config = {
        .broker.address.uri = CONFIG_IOT_BROKER_URI,
        .credentials.username = CONFIG_IOT_DEVICE_ID,
        .credentials.client_id = CONFIG_IOT_DEVICE_ID,
        .credentials.authentication.password = CONFIG_IOT_MQTT_PASSWORD,
        .outbox.limit = SEND_QUEUE_LIMIT_BYTES,
        /* The first attempt usually precedes the IP address; the 10 s default would overflow a short-period outbox. */
        .network.reconnect_timeout_ms = 2000,
    };
    s_client = esp_mqtt_client_init(&config);
    ESP_ERROR_CHECK(s_client ? ESP_OK : ESP_FAIL);
    ESP_ERROR_CHECK(esp_mqtt_client_register_event(s_client, ESP_EVENT_ANY_ID, on_mqtt, NULL));
    ESP_ERROR_CHECK(esp_mqtt_client_start(s_client));
}

void app_main(void)
{
    ESP_ERROR_CHECK(nvs_flash_init()); /* a failure here needs a person: erasing NVS would destroy device data */
    ESP_ERROR_CHECK(telemetry_id_valid(CONFIG_IOT_DEVICE_ID) ? ESP_OK : ESP_ERR_INVALID_ARG);
    static outbox_t outbox;
    outbox_reset(&outbox);
    s_acks = xQueueCreate(OUTBOX_CAPACITY, sizeof(ack_t));
    ESP_ERROR_CHECK(s_acks ? ESP_OK : ESP_ERR_NO_MEM);

    if (!OFFLINE) {
        network_start(); /* first: with Wi-Fi, the radio also seeds the random number generator */
    }
    snprintf(s_boot_id, sizeof(s_boot_id), "b-%08" PRIx32 "%08" PRIx32, esp_random(), esp_random());
    if (!OFFLINE) {
        mqtt_start();
    }
    ESP_LOGI(TAG, "ready device=%s boot=%s", CONFIG_IOT_DEVICE_ID, s_boot_id);

    const int64_t limit = CONFIG_IOT_SAMPLE_COUNT; /* 0 = never stop */
    int64_t taken = 0;
    bool done = false;
    uint32_t reported = 0;
    TickType_t next = xTaskGetTickCount();
    while (true) {
        ack_t ack;
        while (xQueueReceive(s_acks, &ack, 0) == pdTRUE) {
            if (!outbox_ack(&outbox, ack.seq)) {
                continue;
            }
            if (ack.rejected) {
                outbox.dropped++; /* it can never be stored, so it is released, and counted as lost */
                ESP_LOGE(TAG, "rejected seq=%" PRIu64, ack.seq);
            } else {
                ESP_LOGI(TAG, "acked seq=%" PRIu64 " pending=%u dropped=%" PRIu32, ack.seq, (unsigned)outbox.count,
                         outbox.dropped);
            }
        }
        if (limit == 0 || taken < limit) {
            double value = 0;
            bool ok = sensor_read((uint32_t)taken++, &value);
            outbox_add(&outbox, reading_classify(ok, value, -40.0, 85.0), (uint64_t)(esp_timer_get_time() / 1000));
        }

        if (outbox.dropped != reported) {
            reported = outbox.dropped;
            ESP_LOGW(TAG, "samples lost so far: %" PRIu32, reported);
        }

        /* Resend only once ESP-MQTT has sent the previous round, or copies would pile up on a stalled link. */
        const bool send = !OFFLINE && s_subscribed && esp_mqtt_client_get_outbox_size(s_client) == 0;
        char json[TELEMETRY_JSON_MAX];
        for (size_t i = 0; i < outbox.count; i++) {
            size_t length = telemetry_encode(json, sizeof(json), CONFIG_IOT_DEVICE_ID, s_boot_id, "temperature", "Cel",
                                             outbox_peek(&outbox, i));
            if (length == 0) {
                ESP_LOGE(TAG, "encode failed: check the device id");
            } else if (OFFLINE) {
                printf("TELEMETRY %s\n", json);
            } else if (send
                       /* enqueue does not block this task on the network */
                       && esp_mqtt_client_enqueue(s_client, s_telemetry_topic, json, (int)length, 1, 0, true) < 0) {
                ESP_LOGW(TAG, "send queue refused a sample; it stays pending");
            }
        }
        while (OFFLINE && outbox.count) { /* nothing to wait for: printing is delivery */
            outbox_ack(&outbox, outbox_peek(&outbox, 0)->seq);
        }
        if (!done && limit > 0 && taken >= limit && outbox.count == 0) {
            done = true;
            ESP_LOGI(TAG, "IOT_DONE samples=%" PRId64 " dropped=%" PRIu32, taken, outbox.dropped);
        }
        vTaskDelayUntil(&next, pdMS_TO_TICKS(CONFIG_IOT_SAMPLE_PERIOD_MS));
    }
}
