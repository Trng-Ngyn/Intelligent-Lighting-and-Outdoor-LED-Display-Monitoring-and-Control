/* Host-side vectors for the portable DIM command parser/actuator state.
 *
 * No ESP-IDF headers: this is the executable specification for
 * pccom_command.c and pccom_actuator.c on the host and is the same code the
 * firmware runs.
 */
#include <cassert>
#include <cstdint>
#include <cstring>

#include "pccom_actuator.h"
#include "pccom_command.h"

static const char *kValid =
    "{\"action\":\"DIM\",\"actor\":\"adaptive-lighting\","
    "\"command_id\":\"ca1e1d49-fda1-4894-b98e-cb09353d5f79\","
    "\"expires_at\":1794660501,\"requested_value\":65,"
    "\"source\":\"ADAPTIVE_LIGHTING\"}";

static void test_parse_valid(void)
{
    pccom_dim_command_t cmd;
    assert(pccom_command_parse_dim(kValid, std::strlen(kValid), &cmd));
    assert(std::strcmp(cmd.command_id,
                       "ca1e1d49-fda1-4894-b98e-cb09353d5f79") == 0);
    assert(std::strcmp(cmd.action, "DIM") == 0);
    assert(cmd.requested_value == 65);
    assert(cmd.expires_at == 1794660501);
}

static void test_parse_rejects(void)
{
    const char *out_of_range =
        "{\"command_id\":\"c1\",\"action\":\"DIM\",\"requested_value\":101,"
        "\"expires_at\":1794660501}";
    const char *negative =
        "{\"command_id\":\"c1\",\"action\":\"DIM\",\"requested_value\":-1,"
        "\"expires_at\":1794660501}";
    const char *wrong_action =
        "{\"command_id\":\"c1\",\"action\":\"SWITCH\",\"requested_value\":50,"
        "\"expires_at\":1794660501}";
    const char *missing_id =
        "{\"action\":\"DIM\",\"requested_value\":50,\"expires_at\":1794660501}";
    const char *missing_expiry =
        "{\"command_id\":\"c1\",\"action\":\"DIM\",\"requested_value\":50}";
    const char *not_json = "DIM 50";

    pccom_dim_command_t cmd;
    assert(!pccom_command_parse_dim(out_of_range, std::strlen(out_of_range), &cmd));
    assert(!pccom_command_parse_dim(negative, std::strlen(negative), &cmd));
    assert(!pccom_command_parse_dim(wrong_action, std::strlen(wrong_action), &cmd));
    /* command_id is still available so a signed bad action can get REJECTED. */
    assert(std::strcmp(cmd.command_id, "c1") == 0);
    assert(!pccom_command_parse_dim(missing_id, std::strlen(missing_id), &cmd));
    assert(cmd.command_id[0] == '\0');
    assert(!pccom_command_parse_dim(missing_expiry, std::strlen(missing_expiry), &cmd));
    assert(!pccom_command_parse_dim(not_json, std::strlen(not_json), &cmd));
}

static void test_parse_ignores_nested_fields(void)
{
    const char *nested =
        "{\"meta\":{\"requested_value\":99,\"action\":\"SWITCH\"},"
        "\"command_id\":\"nested-1\",\"action\":\"DIM\","
        "\"requested_value\":20,\"expires_at\":1794660501}";
    pccom_dim_command_t cmd;
    assert(pccom_command_parse_dim(nested, std::strlen(nested), &cmd));
    assert(cmd.requested_value == 20);
    assert(std::strcmp(cmd.action, "DIM") == 0);
}

static void test_validate_window_and_expiry(void)
{
    pccom_dim_command_t cmd;
    assert(pccom_command_parse_dim(kValid, std::strlen(kValid), &cmd));

    const int64_t now = 1794660440618LL;
    assert(pccom_command_validate_dim(&cmd, now, now) == PCCOM_DIM_OK);

    /* Inside the +/-30 s window. */
    assert(pccom_command_validate_dim(&cmd, now, now - 29000) == PCCOM_DIM_OK);
    assert(pccom_command_validate_dim(&cmd, now, now + 29000) == PCCOM_DIM_OK);

    /* Outside the replay window -> REJECTED even if not expired. */
    assert(pccom_command_validate_dim(&cmd, now, now - 31000) ==
           PCCOM_DIM_REJECTED);

    /* expires_at is epoch seconds; now is past it -> EXPIRED. */
    const int64_t after_expiry = 1794660502LL * 1000;
    assert(pccom_command_validate_dim(&cmd, after_expiry, after_expiry) ==
           PCCOM_DIM_EXPIRED);
}

static void test_replay_cache(void)
{
    pccom_command_replay_t cache;
    pccom_command_replay_init(&cache);
    assert(!pccom_command_replay_check_and_add(&cache, "cmd-1"));
    assert(pccom_command_replay_check_and_add(&cache, "cmd-1"));
    assert(!pccom_command_replay_check_and_add(&cache, "cmd-2"));
    /* Empty id is never stored and is treated as already seen. */
    assert(pccom_command_replay_check_and_add(&cache, ""));
}

static void test_result_renderer(void)
{
    char out[512];
    const int written = pccom_render_dim_result_json(
        "ca1e1d49-fda1-4894-b98e-cb09353d5f79", "LGT_NODE_001",
        1794660441, "EXECUTED", "DIM applied (commanded state)", 65,
        "COMMANDED_PWM", out, sizeof(out));
    assert(written > 0);
    assert(static_cast<size_t>(written) < sizeof(out));
    assert(std::strstr(out, "\"status\":\"EXECUTED\"") != nullptr);
    assert(std::strstr(out, "\"observed_value\":65") != nullptr);
    assert(std::strstr(out, "\"command_id\":\"ca1e1d49-fda1-4894-b98e-cb09353d5f79\"") !=
           nullptr);

    /* Truncation must be detectable by the caller. */
    char tiny[16];
    const int truncated = pccom_render_dim_result_json(
        "c1", "LGT_NODE_001", 1, "REJECTED", "x", 0, "COMMANDED", tiny,
        sizeof(tiny));
    assert(truncated >= static_cast<int>(sizeof(tiny)));
}

static void test_actuator_state(void)
{
    pccom_actuator_state_t state;
    pccom_actuator_state_init(&state);
    assert(!state.valid);
    assert(!state.relay_on);

    state.valid = true;
    pccom_actuator_state_apply(&state, 65);
    assert(state.dimming_pct == 65);
    assert(state.relay_on);

    pccom_actuator_state_apply(&state, 0);
    assert(state.dimming_pct == 0);
    assert(!state.relay_on);

    pccom_actuator_state_apply(&state, 200);
    assert(state.dimming_pct == 100);
    assert(state.relay_on);
}

int main(void)
{
    test_parse_valid();
    test_parse_rejects();
    test_parse_ignores_nested_fields();
    test_validate_window_and_expiry();
    test_replay_cache();
    test_result_renderer();
    test_actuator_state();
    return 0;
}
