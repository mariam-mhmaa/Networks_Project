#include "responder.h"

bool benchmark_respond(benchmark_counts *counts, const uint8_t *record, size_t length,
                       benchmark_emit_fn emit, void *context)
{
    const uint8_t *reply = benchmark_atr_echo(record, length);
    if (!reply) {
        ++counts->invalid_records;
        return true;
    }
    ++counts->valid_records;
    if (emit(reply, length, context)) return true;
    ++counts->tx_errors;
    return false;
}
