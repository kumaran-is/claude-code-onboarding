#include "network.h"

#include "sdkconfig.h"

#if CONFIG_IOT_NETWORK_NONE

void network_start(void)
{
}

#else

#include <string.h>

#include "esp_event.h"
#include "esp_log.h"
#include "esp_netif.h"
#if CONFIG_IOT_NETWORK_OPENETH
#include "esp_eth.h"
#include "esp_eth_mac_openeth.h"
#include "esp_eth_netif_glue.h"
#else
#include "esp_wifi.h"
#endif

static const char *TAG = "network";

static void on_got_ip(void *arg, esp_event_base_t base, int32_t id, void *data)
{
    ESP_LOGI(TAG, "got an IP address");
}

#if CONFIG_IOT_NETWORK_OPENETH

static void start_interface(void)
{
    eth_mac_config_t mac_config = ETH_MAC_DEFAULT_CONFIG();
    eth_phy_config_t phy_config = ETH_PHY_DEFAULT_CONFIG();
    phy_config.autonego_timeout_ms = 100;
    esp_eth_config_t config = ETH_DEFAULT_CONFIG(esp_eth_mac_new_openeth(&mac_config),
                                                 esp_eth_phy_new_generic(&phy_config));
    esp_eth_handle_t eth = NULL;
    ESP_ERROR_CHECK(esp_eth_driver_install(&config, &eth));

    esp_netif_config_t netif_config = ESP_NETIF_DEFAULT_ETH();
    esp_netif_t *netif = esp_netif_new(&netif_config);
    ESP_ERROR_CHECK(esp_netif_attach(netif, esp_eth_new_netif_glue(eth)));
    ESP_ERROR_CHECK(esp_event_handler_register(IP_EVENT, IP_EVENT_ETH_GOT_IP, on_got_ip, NULL));
    ESP_ERROR_CHECK(esp_eth_start(eth));
}

#else

static void on_wifi(void *arg, esp_event_base_t base, int32_t id, void *data)
{
    /* The driver reports each failed or lost connection; ask again. */
    if (id == WIFI_EVENT_STA_START || id == WIFI_EVENT_STA_DISCONNECTED) {
        esp_wifi_connect();
    }
}

static void start_interface(void)
{
    esp_netif_create_default_wifi_sta();
    wifi_init_config_t init = WIFI_INIT_CONFIG_DEFAULT();
    ESP_ERROR_CHECK(esp_wifi_init(&init));
    ESP_ERROR_CHECK(esp_event_handler_register(WIFI_EVENT, ESP_EVENT_ANY_ID, on_wifi, NULL));
    ESP_ERROR_CHECK(esp_event_handler_register(IP_EVENT, IP_EVENT_STA_GOT_IP, on_got_ip, NULL));

    wifi_config_t config = { 0 };
    /* These fields are not NUL-terminated when full, so a 32-byte SSID or 64-digit key must not be cut short. */
    const size_t ssid_length = strlen(CONFIG_IOT_WIFI_SSID), key_length = strlen(CONFIG_IOT_WIFI_PASSWORD);
    ESP_ERROR_CHECK(ssid_length <= sizeof(config.sta.ssid) && key_length <= sizeof(config.sta.password)
                        ? ESP_OK
                        : ESP_ERR_INVALID_SIZE);
    memcpy(config.sta.ssid, CONFIG_IOT_WIFI_SSID, ssid_length);
    memcpy(config.sta.password, CONFIG_IOT_WIFI_PASSWORD, key_length);
    ESP_ERROR_CHECK(esp_wifi_set_mode(WIFI_MODE_STA));
    ESP_ERROR_CHECK(esp_wifi_set_config(WIFI_IF_STA, &config));
    ESP_ERROR_CHECK(esp_wifi_start());
}

#endif

void network_start(void)
{
    ESP_ERROR_CHECK(esp_netif_init());
    ESP_ERROR_CHECK(esp_event_loop_create_default());
    start_interface();
}

#endif
