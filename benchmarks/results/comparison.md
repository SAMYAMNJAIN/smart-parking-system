# Standalone vs Sharded - measured results

- **Standalone**: MongoDB 8.0.34, run 20261109_151428, shards=-, dataset={'locations': 200, 'slots': 10000, 'reservations_initial': 20000, 'initial_load_seconds': 4.0}, runs=5, ops/run=500, threads=8, env={'os': 'Windows-11-10.0.26300-SP0', 'python': '3.12.10', 'cpu': 'Intel64 Family 6 Model 186 Stepping 3, GenuineIntel', 'cpu_count': 12, 'ram_gb': 16.8}
- **Sharded**: MongoDB 8.0.34, run 20261109_151551, shards=['shard1RS', 'shard2RS'], dataset={'locations': 200, 'slots': 10000, 'reservations_initial': 20000, 'initial_load_seconds': 1.68}, runs=5, ops/run=500, threads=8, env={'os': 'Windows-11-10.0.26300-SP0', 'python': '3.12.10', 'cpu': 'Intel64 Family 6 Model 186 Stepping 3, GenuineIntel', 'cpu_count': 12, 'ram_gb': 16.8}

| Workload | SA avg ms | SH avg ms | SA p95 ms | SH p95 ms | SA ops/s | SH ops/s | SH shards contacted | errors SA/SH |
|---|---|---|---|---|---|---|---|---|
| insert_reservations_batch | 161.388 | 205.661 | 161.388 | 205.661 | 14443.272 | 10982.754 | n/a | 0/0 |
| point_read_by_id | 3.128 | 4.928 | 4.48 | 7.615 | 340.542 | 213.346 | 2 | 0/0 |
| point_read_by_shard_key | 3.817 | 4.045 | 5.629 | 6.1 | 271.188 | 281.458 | 1 | 0/0 |
| availability_by_parking | 4.393 | 4.642 | 6.721 | 7.75 | 241.352 | 221.052 | 1 | 0/0 |
| geospatial_nearby_5km | 6.471 | 5.626 | 11.246 | 8.87 | 169.692 | 180.672 | 1 | 0/0 |
| reservation_conflict_check | 4.121 | 4.539 | 5.913 | 7.257 | 247.902 | 221.632 | 1 | 0/0 |
| reservation_history_by_user | 4.784 | 6.231 | 6.925 | 9.68 | 210.764 | 184.314 | 2 | 0/0 |
| concurrent_mixed_8_threads | 9.982 | 12.059 | 17.287 | 23.601 | 787.072 | 798.08 | n/a | 0/0 |

Note: a local Docker cluster on one machine shows routing behaviour and overhead; it does not prove production-scale horizontal scaling.