idf_component_register(
    SRCS
        "main.c"
        "pccom_nvs.c"
        "pccom_provision.c"
        "pccom_security.c"
        "pccom_telemetry.c"
        "pccom_network.c"
        "pccom_reserved.c"
        "pccom_sensor_logic.c"
        "pccom_sensors.c"
        "pccom_payload.c"
        "pccom_command.c"
        "pccom_actuator.c"
        "pccom_actuator_esp.c"
    INCLUDE_DIRS "."
)
