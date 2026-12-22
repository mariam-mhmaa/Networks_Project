# Milestone 2 production integration requirements

Source is the official MCT431 Project Fall 26 brief, Project Requirements I–XI, Benchmarking, and Milestone 2 items 1–5.

| Requirement | Existing implementation and invariant | Integration target |
| --- | --- | --- |
| I and Milestone 2.3 | A's production and benchmark applications are separate. The benchmark gateway implements six profiles and records the common ATR metrics. | Operator-selectable mode with a single A image and exclusive serial ownership. |
| II–VI | The production and inspection coordinators and shared station application own allocation, queue, timers and batch states. B alone computes the verdict from frozen configuration. | Preserve these owners. Compare the same actual application lifecycle over each inspection carrier. |
| VII–IX and Milestone 2.1 | The inspection controller and station protocol distinguish receipt, acceptance and completion. Job or command ID, station boot ID, batch ID and run number fence execution. Controllers retry immutable requests and use bounded QUERY/RETIRE recovery. A's serial ATR sequence and new carrier transaction IDs identify attempts independently of operation identity. | Carry the same station envelope over custom TCP, MQTT QoS 1 and Modbus. Keep stale-result and duplicate policy in the application. |
| X and Milestone 2.2 | The operator service is the command registry, lease and state authority. Its HTTP and WebSocket routes are already deployed. | MQTT sessions with broker authentication and topic ACLs using the same command admission path. The brief requires authenticated and authorized access and rejection logging. It does not mandate TLS. |
| Milestone 2.4 | Benchmark plans can omit, corrupt after CRC, clone a received record, and reconnect in the same run. | Add an explicitly selected retransmission of the same ATR on the selected carrier. Exercise broker-level command denial and application-level rejection separately. |
| Milestone 2.5 | Benchmark campaigns and analysis separate software and physical evidence. | Produce repeatable inspection comparison runs, preserve raw evidence and leave protocol selection to measurements. |

The shared resources are A's UART, A's boot-scoped station state, the gateway production coordinator, the inspection link and the broker. Switching modes must fence requests at both the gateway and A. Switching while work or recovery is active is refused. Returning from benchmarking establishes fresh production readiness before admitting another batch. Production, operator and benchmark MQTT topic namespaces are distinct. Production history and benchmark evidence have separate output paths.
