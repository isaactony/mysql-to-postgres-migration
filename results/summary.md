| Phase | Seconds | Read p50 | Read p99 | Write p50 | Write p99 |
|---|---|---|---|---|---|
| MySQL, before change capture | 86 | 1.04 | 3.89 | 2.59 | 6.71 |
| MySQL, triggers on, during bulk copy | 62 | 1.77 | 12.16 | 4.69 | 17.66 |
| MySQL, triggers on, sync running | 55 | 0.87 | 1.74 | 2.51 | 6.47 |
| PostgreSQL, after cutover | 184 | 0.72 | 1.26 | 1.22 | 6.59 |

Requests: 546,361 (489,784 MySQL, 56,577 PostgreSQL), failed 0, wrong 0
Cutover write pause: 87 ms; slowest write in that second 103 ms
Sync caught up 221,889 changes in 18 s
