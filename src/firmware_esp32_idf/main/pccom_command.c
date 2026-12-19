#include "pccom_command.h"

#include <stdio.h>
#include <stdlib.h>
#include <string.h>

typedef enum {
    JSON_STRING,
    JSON_NUMBER,
} json_kind_t;

static const char *skip_ws(const char *p, const char *end)
{
    while (p < end && (*p == ' ' || *p == '\t' || *p == '\n' || *p == '\r')) {
        ++p;
    }
    return p;
}

static bool scan_string(const char **cursor, const char *end,
                        const char **start, size_t *length)
{
    const char *p = *cursor;
    if (p >= end || *p != '"') {
        return false;
    }
    ++p;
    *start = p;
    while (p < end && *p != '"') {
        if (*p == '\\') {
            ++p;
            if (p >= end) {
                return false;
            }
        }
        ++p;
    }
    if (p >= end) {
        return false;
    }
    *length = (size_t)(p - *start);
    *cursor = p + 1;
    return true;
}

/* Locate a scalar field in the top-level JSON object only. This keeps a nested
 * object (for example an "evidence" block) from shadowing a top-level key. */
static bool find_field(const char *json, size_t len, const char *key,
                       const char **value, size_t *value_len,
                       json_kind_t *kind)
{
    if (json == NULL || key == NULL) {
        return false;
    }
    const char *p = json;
    const char *end = json + len;
    const size_t key_len = strlen(key);

    p = skip_ws(p, end);
    if (p >= end || *p != '{') {
        return false;
    }
    ++p;

    for (;;) {
        p = skip_ws(p, end);
        if (p >= end) {
            return false;
        }
        if (*p == ',') {
            ++p;
            continue;
        }
        if (*p == '}') {
            return false;
        }

        const char *key_start = NULL;
        size_t found_key_len = 0;
        if (!scan_string(&p, end, &key_start, &found_key_len)) {
            return false;
        }
        p = skip_ws(p, end);
        if (p >= end || *p != ':') {
            return false;
        }
        ++p;
        p = skip_ws(p, end);
        if (p >= end) {
            return false;
        }

        const bool match =
            found_key_len == key_len && memcmp(key_start, key, key_len) == 0;

        if (*p == '"') {
            const char *value_start = NULL;
            size_t found_value_len = 0;
            if (!scan_string(&p, end, &value_start, &found_value_len)) {
                return false;
            }
            if (match) {
                *value = value_start;
                *value_len = found_value_len;
                *kind = JSON_STRING;
                return true;
            }
        } else if (*p == '{' || *p == '[') {
            const char open = *p;
            const char close = (open == '{') ? '}' : ']';
            int depth = 0;
            while (p < end) {
                if (*p == '"') {
                    const char *ignored = NULL;
                    size_t ignored_len = 0;
                    if (!scan_string(&p, end, &ignored, &ignored_len)) {
                        return false;
                    }
                    continue;
                }
                if (*p == open) {
                    ++depth;
                } else if (*p == close) {
                    --depth;
                    ++p;
                    if (depth == 0) {
                        break;
                    }
                    continue;
                }
                ++p;
            }
            if (match) {
                return false; /* nested object/array is not a scalar field */
            }
        } else {
            const char *value_start = p;
            while (p < end && *p != ',' && *p != '}' && *p != ' ' &&
                   *p != '\t' && *p != '\n' && *p != '\r') {
                ++p;
            }
            if (match) {
                *value = value_start;
                *value_len = (size_t)(p - value_start);
                *kind = JSON_NUMBER;
                return true;
            }
        }

        p = skip_ws(p, end);
        if (p < end && *p == ',') {
            ++p;
            continue;
        }
        if (p < end && *p == '}') {
            return false;
        }
    }
}

bool pccom_json_field_string(const char *json, size_t len, const char *key,
                             char *out, size_t out_size)
{
    const char *value = NULL;
    size_t value_len = 0;
    json_kind_t kind = JSON_STRING;

    if (out == NULL || out_size == 0) {
        return false;
    }
    out[0] = '\0';
    if (!find_field(json, len, key, &value, &value_len, &kind) ||
        kind != JSON_STRING || value_len >= out_size) {
        return false;
    }
    memcpy(out, value, value_len);
    out[value_len] = '\0';
    return true;
}

bool pccom_json_field_int64(const char *json, size_t len, const char *key,
                            int64_t *out)
{
    const char *value = NULL;
    size_t value_len = 0;
    json_kind_t kind = JSON_NUMBER;

    if (out == NULL) {
        return false;
    }
    if (!find_field(json, len, key, &value, &value_len, &kind) ||
        kind != JSON_NUMBER || value_len == 0 || value_len >= 32) {
        return false;
    }

    char text[32];
    memcpy(text, value, value_len);
    text[value_len] = '\0';

    char *parse_end = NULL;
    const long long parsed = strtoll(text, &parse_end, 10);
    if (parse_end == text || parse_end == NULL || *parse_end != '\0') {
        return false;
    }
    *out = (int64_t)parsed;
    return true;
}

static bool safe_id(const char *text)
{
    if (text == NULL || text[0] == '\0') {
        return false;
    }
    for (const char *p = text; *p != '\0'; ++p) {
        const bool allowed = (*p >= 'a' && *p <= 'z') ||
                             (*p >= 'A' && *p <= 'Z') ||
                             (*p >= '0' && *p <= '9') || *p == '-' ||
                             *p == '_' || *p == ':' || *p == '.';
        if (!allowed) {
            return false;
        }
    }
    return true;
}

void pccom_command_replay_init(pccom_command_replay_t *cache)
{
    if (cache != NULL) {
        memset(cache, 0, sizeof(*cache));
    }
}

bool pccom_command_replay_check_and_add(pccom_command_replay_t *cache,
                                        const char *command_id)
{
    if (cache == NULL) {
        return false;
    }
    if (command_id == NULL || command_id[0] == '\0') {
        return true;
    }
    for (size_t i = 0; i < PCCOM_COMMAND_REPLAY_SLOTS; ++i) {
        if (strcmp(cache->ids[i], command_id) == 0) {
            return true;
        }
    }

    strncpy(cache->ids[cache->next], command_id, PCCOM_COMMAND_ID_MAX - 1);
    cache->ids[cache->next][PCCOM_COMMAND_ID_MAX - 1] = '\0';
    cache->next = (uint8_t)((cache->next + 1u) % PCCOM_COMMAND_REPLAY_SLOTS);
    return false;
}

bool pccom_command_parse_dim(const char *json, size_t len,
                             pccom_dim_command_t *out)
{
    if (out == NULL) {
        return false;
    }
    memset(out, 0, sizeof(*out));
    if (json == NULL || len == 0) {
        return false;
    }

    bool ok = true;

    if (!pccom_json_field_string(json, len, "command_id", out->command_id,
                                 sizeof(out->command_id)) ||
        !safe_id(out->command_id)) {
        ok = false;
    }
    if (!pccom_json_field_string(json, len, "action", out->action,
                                 sizeof(out->action)) ||
        strcmp(out->action, "DIM") != 0) {
        ok = false;
    }

    int64_t requested = 0;
    if (!pccom_json_field_int64(json, len, "requested_value", &requested) ||
        requested < 0 || requested > 100) {
        ok = false;
    } else {
        out->requested_value = (int)requested;
    }

    if (!pccom_json_field_int64(json, len, "expires_at", &out->expires_at)) {
        ok = false;
    }

    return ok;
}

pccom_dim_outcome_t pccom_command_validate_dim(const pccom_dim_command_t *cmd,
                                               int64_t now_ms, int64_t ts_ms)
{
    if (cmd == NULL) {
        return PCCOM_DIM_REJECTED;
    }
    int64_t delta = now_ms - ts_ms;
    if (delta < 0) {
        delta = -delta;
    }
    if (delta > PCCOM_COMMAND_CLOCK_SKEW_MS) {
        return PCCOM_DIM_REJECTED;
    }
    if (now_ms / 1000 > cmd->expires_at) {
        return PCCOM_DIM_EXPIRED;
    }
    return PCCOM_DIM_OK;
}

int pccom_render_dim_result_json(const char *command_id, const char *asset_id,
                                 int64_t device_time, const char *status,
                                 const char *reason, int observed_value,
                                 const char *evidence_source, char *out,
                                 size_t out_size)
{
    if (command_id == NULL || asset_id == NULL || status == NULL || out == NULL ||
        out_size == 0) {
        return -1;
    }
    if (reason == NULL) {
        reason = "";
    }
    if (evidence_source == NULL) {
        evidence_source = "COMMANDED";
    }

    return snprintf(
        out, out_size,
        "{\"command_id\":\"%s\",\"asset_id\":\"%s\",\"device_time\":%lld,"
        "\"status\":\"%s\",\"reason\":\"%s\",\"observed_value\":%d,"
        "\"evidence_source\":\"%s\"}",
        command_id, asset_id, (long long)device_time, status, reason,
        observed_value, evidence_source);
}
