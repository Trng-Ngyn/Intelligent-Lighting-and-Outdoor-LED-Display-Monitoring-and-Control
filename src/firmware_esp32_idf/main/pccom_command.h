/* Portable DIM command parsing/validation for the ESP-IDF firmware.
 *
 * This module has no ESP-IDF, FreeRTOS or heap dependency. The firmware and the
 * host test harness (tests/cpp/test_dim_command.cpp) compile the exact same
 * source so the contract can be verified without a board.
 *
 * Wire contract (docs/specifications/MQTT5_COMMUNICATION_PROTOCOL.md):
 *   topic   commands/v1/{site}/{type}/{id}/dim
 *   payload {"command_id":"...","actor":"...","action":"DIM",
 *            "requested_value":0..100,"expires_at":<epoch seconds>}
 *   result  commands/v1/{site}/{type}/{id}/dim/result
 */
#ifndef PCCOM_COMMAND_H
#define PCCOM_COMMAND_H

#include <stdbool.h>
#include <stddef.h>
#include <stdint.h>

#ifdef __cplusplus
extern "C" {
#endif

#define PCCOM_COMMAND_ID_MAX 64
#define PCCOM_COMMAND_ACTION_MAX 16
#define PCCOM_COMMAND_REPLAY_SLOTS 8

/* Accept a command whose ts_ms is within this window of the device clock. */
#define PCCOM_COMMAND_CLOCK_SKEW_MS 30000

/* Validation outcome. The handler maps these to the wire status strings. */
typedef enum {
    PCCOM_DIM_OK = 0,
    PCCOM_DIM_REJECTED = 1,
    PCCOM_DIM_EXPIRED = 2,
} pccom_dim_outcome_t;

typedef struct {
    char command_id[PCCOM_COMMAND_ID_MAX];
    char action[PCCOM_COMMAND_ACTION_MAX];
    int requested_value;
    int64_t expires_at; /* epoch seconds */
} pccom_dim_command_t;

/* Small fixed-size cache that rejects duplicate command_id delivery (QoS 1
 * redelivery) before the command is actuated again. */
typedef struct {
    char ids[PCCOM_COMMAND_REPLAY_SLOTS][PCCOM_COMMAND_ID_MAX];
    uint8_t next;
} pccom_command_replay_t;

void pccom_command_replay_init(pccom_command_replay_t *cache);

/* Returns true when command_id is already cached. Otherwise stores it and
 * returns false. An empty/NULL id is treated as already seen (never store). */
bool pccom_command_replay_check_and_add(pccom_command_replay_t *cache,
                                        const char *command_id);

/* Parse and structurally validate a DIM payload. Returns false when the JSON is
 * malformed or required fields are missing/out of range. command_id is filled
 * even on failure when it can be extracted, so the caller can still answer a
 * signed but invalid command with REJECTED. */
bool pccom_command_parse_dim(const char *json, size_t len,
                             pccom_dim_command_t *out);

/* Time-based validation. now_ms and ts_ms are epoch milliseconds.
 * Returns EXPIRED when the command is past expires_at, REJECTED when ts_ms is
 * outside the replay window, otherwise OK. */
pccom_dim_outcome_t pccom_command_validate_dim(const pccom_dim_command_t *cmd,
                                               int64_t now_ms, int64_t ts_ms);

/* Render the dim/result payload. status is "EXECUTED", "REJECTED" or
 * "EXPIRED". Returns the snprintf length: negative on error, >= out_size when
 * truncated, so callers must reject a truncated result. */
int pccom_render_dim_result_json(const char *command_id, const char *asset_id,
                                 int64_t device_time, const char *status,
                                 const char *reason, int observed_value,
                                 const char *evidence_source, char *out,
                                 size_t out_size);

/* Minimal flat-object JSON field helpers used by the firmware parser. They do
 * not allocate and stop at the top-level object boundary. */
bool pccom_json_field_string(const char *json, size_t len, const char *key,
                             char *out, size_t out_size);
bool pccom_json_field_int64(const char *json, size_t len, const char *key,
                            int64_t *out);

#ifdef __cplusplus
}
#endif

#endif /* PCCOM_COMMAND_H */
