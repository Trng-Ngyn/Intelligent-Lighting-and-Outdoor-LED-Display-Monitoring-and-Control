/* Host-side vectors for the portable sensor logic used by the ESP-IDF firmware.
 *
 * This file deliberately avoids ESP-IDF headers so it can be compiled with the
 * host g++ (and in CI) without a board. It is the executable specification for
 * pccom_sensor_logic.c.
 */
#include <cassert>
#include <cmath>
#include <cstdint>

#include "pccom_sensor_logic.h"

static bool near(float actual, float expected)
{
    return std::fabs(actual - expected) < 0.01f;
}

static void test_bh1750_raw_to_lux(void)
{
    float lux = -1.0f;

    assert(pccom_bh1750_raw_to_lux(0, &lux));
    assert(near(lux, 0.0f));

    assert(pccom_bh1750_raw_to_lux(120, &lux));
    assert(near(lux, 100.0f));

    assert(pccom_bh1750_raw_to_lux(65534, &lux));
    assert(lux > 50000.0f);

    /* 0xFFFF is the BH1750 overflow/error marker, not 54612 lux. */
    assert(!pccom_bh1750_raw_to_lux(0xFFFF, &lux));
    assert(!pccom_bh1750_raw_to_lux(100, nullptr));
}

static void test_debounce_holds_until_stable_window(void)
{
    pccom_debounce_t debounce;
    pccom_debounce_init(&debounce, false);

    bool changed = true;
    assert(!pccom_debounce_update(&debounce, true, 0, 40, &changed));
    assert(!changed);

    assert(!pccom_debounce_update(&debounce, true, 39, 40, &changed));
    assert(!changed);

    assert(pccom_debounce_update(&debounce, true, 40, 40, &changed));
    assert(changed);
    assert(debounce.stable_active);
}

static void test_debounce_ignores_contact_bounce(void)
{
    pccom_debounce_t debounce;
    pccom_debounce_init(&debounce, false);

    bool changed = true;
    assert(!pccom_debounce_update(&debounce, true, 0, 40, &changed));
    assert(!pccom_debounce_update(&debounce, false, 10, 40, &changed));
    assert(!pccom_debounce_update(&debounce, true, 20, 40, &changed));
    assert(!pccom_debounce_update(&debounce, false, 30, 40, &changed));
    assert(!pccom_debounce_update(&debounce, true, 39, 40, &changed));

    /* The last raw change was at 39 ms, so 78 ms is still inside the window. */
    assert(!pccom_debounce_update(&debounce, true, 78, 40, &changed));
    assert(!changed);

    assert(pccom_debounce_update(&debounce, true, 79, 40, &changed));
    assert(changed);
    assert(debounce.stable_active);
}

static void test_debounce_single_edge_promotes_on_tick(void)
{
    /* Regression: the firmware receives one ISR edge and then no further
     * event. Previously the candidate never became stable because promotion
     * only happened inside pccom_debounce_update(). */
    pccom_debounce_t debounce;
    pccom_debounce_init(&debounce, false);

    bool changed = false;
    (void)pccom_debounce_update(&debounce, true, 0, 40, &changed);
    assert(!changed);
    assert(!debounce.stable_active);

    assert(!pccom_debounce_tick(&debounce, 39, 40));
    assert(pccom_debounce_tick(&debounce, 40, 40));
    assert(debounce.stable_active);
    assert(debounce.stable_active == debounce.raw_active);
}

static void test_debounce_release(void)
{
    pccom_debounce_t debounce;
    pccom_debounce_init(&debounce, true);

    bool changed = false;
    /* Raw level is already low, but the stable level must remain high until
     * the release has been stable for the full window. */
    assert(pccom_debounce_update(&debounce, false, 100, 40, &changed));
    assert(!changed);
    assert(!pccom_debounce_update(&debounce, false, 140, 40, &changed));
    assert(changed);
    assert(!debounce.stable_active);
}

static void test_occupancy_enter_exit_is_edge_triggered(void)
{
    pccom_occupancy_t occupancy;
    pccom_occupancy_init(&occupancy);

    assert(pccom_occupancy_update(&occupancy, 0x00) == PCCOM_VEHICLE_EVENT_NONE);
    assert(!occupancy.present);

    assert(pccom_occupancy_update(&occupancy, 0x01) == PCCOM_VEHICLE_EVENT_ENTER);
    assert(occupancy.present);
    assert(occupancy.positions_mask == 0x01);
    assert(occupancy.enter_count == 1);
    assert(occupancy.exit_count == 0);

    assert(pccom_occupancy_update(&occupancy, 0x01) == PCCOM_VEHICLE_EVENT_NONE);
    assert(pccom_occupancy_update(&occupancy, 0x03) == PCCOM_VEHICLE_EVENT_NONE);
    assert(occupancy.positions_mask == 0x03);
    assert(occupancy.enter_count == 1);

    assert(pccom_occupancy_update(&occupancy, 0x00) == PCCOM_VEHICLE_EVENT_EXIT);
    assert(!occupancy.present);
    assert(occupancy.exit_count == 1);

    assert(pccom_occupancy_update(&occupancy, 0x02) == PCCOM_VEHICLE_EVENT_ENTER);
    assert(occupancy.present);
    assert(occupancy.positions_mask == 0x02);
    assert(occupancy.enter_count == 2);
    assert(occupancy.exit_count == 1);
}

int main(void)
{
    test_bh1750_raw_to_lux();
    test_debounce_holds_until_stable_window();
    test_debounce_ignores_contact_bounce();
    test_debounce_single_edge_promotes_on_tick();
    test_debounce_release();
    test_occupancy_enter_exit_is_edge_triggered();
    return 0;
}
