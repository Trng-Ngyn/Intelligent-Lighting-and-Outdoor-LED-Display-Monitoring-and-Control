/* Hardware-free W6 virtual device.
 *
 * Feeds synthetic Hall/reed edges through the portable debounce + occupancy
 * logic, then renders the same vehicle alert JSON that the ESP32 publishes.
 * Prints one JSON alert per line so the Python test can verify the contract.
 */
#include <stdbool.h>
#include <stdio.h>
#include <string.h>

#include "pccom_payload.h"
#include "pccom_sensor_logic.h"

#define TS_MS 1794660440618LL
#define SOURCE_TIME 1794660440LL
#define CID_ENTER "11111111-1111-4111-8111-111111111111"
#define CID_EXIT "22222222-2222-4222-8222-222222222222"

static const char *event_name(pccom_vehicle_event_t event)
{
    switch (event) {
    case PCCOM_VEHICLE_EVENT_ENTER:
        return "VEHICLE_ENTER";
    case PCCOM_VEHICLE_EVENT_EXIT:
        return "VEHICLE_EXIT";
    default:
        return "NONE";
    }
}

static void sample(pccom_debounce_t debounce[2], uint32_t now_ms,
                   bool raw_pos1, bool raw_pos2)
{
    bool ignored = false;
    (void)pccom_debounce_update(&debounce[0], raw_pos1, now_ms, 40, &ignored);
    (void)pccom_debounce_update(&debounce[1], raw_pos2, now_ms, 40, &ignored);
}

static pccom_vehicle_event_t poll_stable(pccom_debounce_t debounce[2],
                                         pccom_occupancy_t *occupancy,
                                         uint32_t now_ms, bool *changed_out)
{
    const bool before0 = debounce[0].stable_active;
    const bool before1 = debounce[1].stable_active;
    (void)pccom_debounce_tick(&debounce[0], now_ms, 40);
    (void)pccom_debounce_tick(&debounce[1], now_ms, 40);
    *changed_out = debounce[0].stable_active != before0 ||
                   debounce[1].stable_active != before1;
    if (!*changed_out) {
        return PCCOM_VEHICLE_EVENT_NONE;
    }

    uint8_t mask = 0;
    if (debounce[0].stable_active) {
        mask = (uint8_t)(mask | 0x01u);
    }
    if (debounce[1].stable_active) {
        mask = (uint8_t)(mask | 0x02u);
    }
    return pccom_occupancy_update(occupancy, mask);
}

static int emit_alert(const char *correlation_id, pccom_vehicle_event_t event,
                      uint32_t event_seq, const pccom_occupancy_t *occupancy)
{
    pccom_sensor_snapshot_t sensors = {
        .occupancy = occupancy->present,
        .positions_mask = occupancy->positions_mask,
        .position = 0,
        .lux = 123.4f,
        .lux_valid = true,
        .bh1750_ok = true,
        .actuator_valid = false,
        .dimming_pct = 0,
        .relay_on = false,
    };
    for (uint8_t i = 0; i < PCCOM_VEHICLE_MAX_POSITIONS; ++i) {
        if ((occupancy->positions_mask & (1u << i)) != 0) {
            sensors.position = (uint8_t)(i + 1);
            break;
        }
    }

    char out[1024];
    const int written = pccom_render_vehicle_alert_json(
        "LGT_NODE_001", event_name(event), event_seq, SOURCE_TIME, TS_MS,
        &sensors, out, sizeof(out));
    if (written < 0 || (size_t)written >= sizeof(out)) {
        return 1;
    }
    printf("%s %s\n", correlation_id, out);
    return 0;
}

int main(void)
{
    pccom_debounce_t debounce[2];
    pccom_occupancy_t occupancy;
    pccom_debounce_init(&debounce[0], false);
    pccom_debounce_init(&debounce[1], false);
    pccom_occupancy_init(&occupancy);

    bool changed = false;
    uint32_t event_seq = 0;
    pccom_vehicle_event_t event;

    /* Position 1 occupied: exactly one raw edge at 0 ms. The periodic poll
     * (no second edge) must promote it at 40 ms. */
    sample(debounce, 0, true, false);
    event = poll_stable(debounce, &occupancy, 40, &changed);
    if (event != PCCOM_VEHICLE_EVENT_ENTER ||
        emit_alert(CID_ENTER, event, ++event_seq, &occupancy) != 0) {
        return 1;
    }

    /* Vehicle moves to position 2 without leaving: no alert expected. */
    sample(debounce, 500, false, true);
    event = poll_stable(debounce, &occupancy, 540, &changed);
    if (event != PCCOM_VEHICLE_EVENT_NONE || occupancy.positions_mask != 0x02u) {
        return 1;
    }

    /* Position 2 released: exit alert. */
    sample(debounce, 1000, false, false);
    event = poll_stable(debounce, &occupancy, 1040, &changed);
    if (event != PCCOM_VEHICLE_EVENT_EXIT ||
        emit_alert(CID_EXIT, event, ++event_seq, &occupancy) != 0) {
        return 1;
    }

    return 0;
}
