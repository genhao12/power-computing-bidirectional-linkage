# 公开数据清单

由 code/download_data.py 自动生成 data/manifest.json，本文件是同一清单的可读版本。
所有条目都记录了发布方、下载入口、版本/提交号、许可证、字节数、SHA256 与用途。

| 键 | 状态 | 发布方 | 版本 | 许可证 | 大小 | SHA256(前16) | 用途 |
|---|---|---|---|---|---|---|---|
| alibaba_instance | ok | Alibaba PAI (clusterdata v2020 GPU trace | snapshot of alibaba/clusterdata @ 3858992ca41bf92082e6d6522d | CC-BY-4.0（仓库 cluster-trace-gpu-v2020/LICENSE） | 694.8 MB | 1bf1e423a7ce3f8d | 实例表：机器归属与实际起止（用于 A 组固定窗口与站点映射） |
| alibaba_job | ok | Alibaba PAI (clusterdata v2020 GPU trace | snapshot of alibaba/clusterdata @ 3858992ca41bf92082e6d6522d | CC-BY-4.0（仓库 cluster-trace-gpu-v2020/LICENSE） | 62.1 MB | 5aad7f7caac50113 | 作业表：作业标识与起止 |
| alibaba_task | ok | Alibaba PAI (clusterdata v2020 GPU trace | snapshot of alibaba/clusterdata @ 3858992ca41bf92082e6d6522d | CC-BY-4.0（仓库 cluster-trace-gpu-v2020/LICENSE） | 35.5 MB | cd1d6dc3215d2a86 | 任务表：GPU 申请量、实例数 |
| era5_cds | blocked: 需要 CDS 账号与 API token（本机无 ~/.cdsapirc，环境变量无 CDSAPI_* 凭据） | Copernicus CDS (ECMWF) | ERA5 (CDS) | Copernicus Licence / ERA5 terms | 0 B |  | 方案指定的 14 节点小时级风光输入 |
| license_alibaba_clusterdata | ok | alibaba/clusterdata | commit 3858992ca41bf92082e6d6522ddf0bebd14e838b (2026-10-13T | license text | 18653 B | 9bbc1ea9fe5c96df | 许可证留档 |
| license_matpower | ok | MATPOWER | commit b6c85b0323d20fb801cab3377c803a285d730847 (2026-11-16T | license text | 2074 B | 5d14c09b3e4f2adf | 许可证留档 |
| matpower_case14 | ok | MATPOWER (Cornell University) | commit b6c85b0323d20fb801cab3377c803a285d730847 (2026-11-16T | BSD-3-Clause | 4597 B | 2ffc4e1b734ae6c5 | IEEE 14 节点网架、基础负荷、机组与成本系数 |
| readme_rts_gmlc | ok | GridMod / NREL RTS-GMLC | commit 3ece0d3725c844056132393ee252b3083dd4eab4 (2025-10-23T | 仓库未放置 LICENSE 文件；README 未给出明确许可证，登记为待确认 | 4778 B | 9643002ac6b0d0eb | 来源说明与许可证状态留档 |
| rts_pv_real_time | ok | GridMod / NREL RTS-GMLC | commit 3ece0d3725c844056132393ee252b3083dd4eab4 (2025-10-23T | 未声明（仓库无 LICENSE 文件，README 未提及；使用前需确认） | 10.1 MB | d782314c5fe183ba | 14 节点 PV 可用出力形状（ERA5 不可得时的替代来源，已标注） |
| rts_wind_real_time | ok | GridMod / NREL RTS-GMLC | commit 3ece0d3725c844056132393ee252b3083dd4eab4 (2025-10-23T | 未声明（仓库无 LICENSE 文件，README 未提及；使用前需确认） | 3.5 MB | fc88ecb030cec9e6 | 14 节点风电可用出力形状（ERA5 不可得时的替代来源，已标注） |

## 逐项说明

### alibaba_instance

- 下载入口：https://aliopentrace.oss-cn-beijing.aliyuncs.com/v2020GPUTraces/pai_instance_table.tar.gz
- 本地路径：data\raw\alibaba\pai_instance_table.tar.gz
- 版本：snapshot of alibaba/clusterdata @ 3858992ca41bf92082e6d6522ddf0bebd14e838b
- 许可证：CC-BY-4.0（仓库 cluster-trace-gpu-v2020/LICENSE）
- 字段：job_name, task_name, inst_name, machine, start_time, end_time, status
- 单位：时间戳为秒；machine 为机器标识
- 时区：CST(UTC+8)
- 用途：实例表：机器归属与实际起止（用于 A 组固定窗口与站点映射）
- 备注：约 700 MB，下载耗时较长

### alibaba_job

- 下载入口：https://aliopentrace.oss-cn-beijing.aliyuncs.com/v2020GPUTraces/pai_job_table.tar.gz
- 本地路径：data\raw\alibaba\pai_job_table.tar.gz
- 版本：snapshot of alibaba/clusterdata @ 3858992ca41bf92082e6d6522ddf0bebd14e838b
- 许可证：CC-BY-4.0（仓库 cluster-trace-gpu-v2020/LICENSE）
- 字段：job_name, user, status, start_time, end_time
- 单位：时间戳为秒（相对 2020-07-01 00:00:00）
- 时区：CST(UTC+8)
- 用途：作业表：作业标识与起止
- 备注：Alibaba PAI 2020 年 7-8 月生产集群轨迹

### alibaba_task

- 下载入口：https://aliopentrace.oss-cn-beijing.aliyuncs.com/v2020GPUTraces/pai_task_table.tar.gz
- 本地路径：data\raw\alibaba\pai_task_table.tar.gz
- 版本：snapshot of alibaba/clusterdata @ 3858992ca41bf92082e6d6522ddf0bebd14e838b
- 许可证：CC-BY-4.0（仓库 cluster-trace-gpu-v2020/LICENSE）
- 字段：job_name, task_name, inst_num, plan_cpu, plan_gpu, status
- 单位：plan_gpu 为百分比(0-100)，plan_cpu 为百分比(100=1 核)
- 时区：CST(UTC+8)
- 用途：任务表：GPU 申请量、实例数
- 备注：-

### era5_cds

- 下载入口：https://cds.climate.copernicus.eu/datasets/reanalysis-era5-single-levels?tab=download
- 本地路径：era5/ (未下载)
- 版本：ERA5 (CDS)
- 许可证：Copernicus Licence / ERA5 terms
- 字段：100m u/v wind, surface net solar radiation, 2m temperature
- 单位：m/s, J/m2, K
- 时区：UTC
- 用途：方案指定的 14 节点小时级风光输入
- 备注：凭据可用时执行: python code/download_data.py --only era5（本脚本目前只登记入口）

### license_alibaba_clusterdata

- 下载入口：https://raw.githubusercontent.com/alibaba/clusterdata/master/cluster-trace-gpu-v2020/LICENSE
- 本地路径：data\raw\alibaba\LICENSE_clusterdata
- 版本：commit 3858992ca41bf92082e6d6522ddf0bebd14e838b (2026-10-13T09:47:22Z)
- 许可证：license text
- 字段：LICENSE 全文
- 单位：n/a
- 时区：n/a
- 用途：许可证留档
- 备注：-

### license_matpower

- 下载入口：https://raw.githubusercontent.com/MATPOWER/matpower/master/LICENSE
- 本地路径：data\raw\matpower\LICENSE
- 版本：commit b6c85b0323d20fb801cab3377c803a285d730847 (2026-11-16T18:49:30Z)
- 许可证：license text
- 字段：LICENSE 全文
- 单位：n/a
- 时区：n/a
- 用途：许可证留档
- 备注：-

### matpower_case14

- 下载入口：https://raw.githubusercontent.com/MATPOWER/matpower/master/data/case14.m
- 本地路径：data\raw\matpower\case14.m
- 版本：commit b6c85b0323d20fb801cab3377c803a285d730847 (2026-11-16T18:49:30Z)
- 许可证：BSD-3-Clause
- 字段：MATPOWER m-file：baseMVA, bus, gen, branch, gencost
- 单位：bus: MW/MVAr/kV/deg；branch: 标幺阻抗、MVA 额定
- 时区：n/a
- 用途：IEEE 14 节点网架、基础负荷、机组与成本系数
- 备注：RATE_A 全为 0，支路限额按方案第 3 节规则由基准潮流标定（见 config/case14.yaml）

### readme_rts_gmlc

- 下载入口：https://raw.githubusercontent.com/GridMod/RTS-GMLC/master/README.md
- 本地路径：data\raw\rts_gmlc\README.md
- 版本：commit 3ece0d3725c844056132393ee252b3083dd4eab4 (2025-10-23T02:33:26Z)
- 许可证：仓库未放置 LICENSE 文件；README 未给出明确许可证，登记为待确认
- 字段：README 全文（含数据说明与引用要求）
- 单位：n/a
- 时区：n/a
- 用途：来源说明与许可证状态留档
- 备注：仓库根目录无 LICENSE 文件（已核）；公开发布，仅用于本研究复现

### rts_pv_real_time

- 下载入口：https://raw.githubusercontent.com/GridMod/RTS-GMLC/master/RTS_Data/timeseries_data_files/PV/REAL_TIME_pv.csv
- 本地路径：data\raw\rts_gmlc\PV\REAL_TIME_pv.csv
- 版本：commit 3ece0d3725c844056132393ee252b3083dd4eab4 (2025-10-23T02:33:26Z)
- 许可证：未声明（仓库无 LICENSE 文件，README 未提及；使用前需确认）
- 字段：datetime_utc + 各光伏电站 5 分钟可用出力 (MW，按装机容量给出)
- 单位：MW；时间为 UTC
- 时区：UTC
- 用途：14 节点 PV 可用出力形状（ERA5 不可得时的替代来源，已标注）
- 备注：替代来源：方案指定 ERA5，但本机无 CDS 凭据；替代口径见 config/assumptions.md

### rts_wind_real_time

- 下载入口：https://raw.githubusercontent.com/GridMod/RTS-GMLC/master/RTS_Data/timeseries_data_files/WIND/REAL_TIME_wind.csv
- 本地路径：data\raw\rts_gmlc\WIND\REAL_TIME_wind.csv
- 版本：commit 3ece0d3725c844056132393ee252b3083dd4eab4 (2025-10-23T02:33:26Z)
- 许可证：未声明（仓库无 LICENSE 文件，README 未提及；使用前需确认）
- 字段：datetime_utc + 各风电场 5 分钟可用出力 (MW)
- 单位：MW；时间为 UTC
- 时区：UTC
- 用途：14 节点风电可用出力形状（ERA5 不可得时的替代来源，已标注）
- 备注：同上
