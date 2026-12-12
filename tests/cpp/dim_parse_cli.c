/* Minimal CLI around the portable DIM parser.
 *
 * The Python contract test feeds the exact bytes produced by the Staging
 * command outbox (``staging_api.dispatcher.command_packet``) into the same
 * ``pccom_command_parse_dim`` the firmware runs. Exit code 1 means "parse
 * rejected"; the command_id is still printed because a signed but malformed
 * command must get a REJECTED result.
 */
#include <stdbool.h>
#include <stdio.h>
#include <string.h>

#include "pccom_command.h"

int main(int argc, char **argv)
{
    if (argc != 2) {
        return 2;
    }

    pccom_dim_command_t cmd;
    const bool ok = pccom_command_parse_dim(argv[1], strlen(argv[1]), &cmd);
    printf("%s %s %d %lld\n", ok ? "OK" : "ERR", cmd.command_id,
           (int)cmd.requested_value, (long long)cmd.expires_at);
    return ok ? 0 : 1;
}
