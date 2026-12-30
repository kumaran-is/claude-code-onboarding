idf_component_register(SRCS "app_main.c" "network.c"
                       INCLUDE_DIRS "."
                       PRIV_REQUIRES domain nvs_flash esp_event esp_netif esp_eth esp_wifi esp_timer mqtt cjson)
