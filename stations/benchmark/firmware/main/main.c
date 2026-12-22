#include "protocol.h"
#include "sdkconfig.h"

#ifdef CONFIG_BENCHMARK_WIFI
#include "network.h"
#endif

void benchmark_start_serial(void);

void app_main(void)
{
    if (!protocol_self_test()) return;
#ifdef CONFIG_BENCHMARK_SERIAL
    benchmark_start_serial();
#endif
#ifdef CONFIG_BENCHMARK_WIFI
    benchmark_start_network();
#endif
}
