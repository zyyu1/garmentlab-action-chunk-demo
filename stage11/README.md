# Stage 11 ｜提高闭环折叠成功率

研究设计与离线实现，2026-12-16。基于 main 345be67272aff98a086f89578c1ac1fbfd12b74b。v9.1.3 发布提交为 0c2c46b。后续提交包含文档和展示更新。基线数字来自 [原始 CSV](../results/raw_results.csv) 与 [失败摘要](../results/summary.json)。仅讨论 Isaac Sim 闭环仿真。尚未批准 GPU、采集或 rollout。

## 先定位失败发生在哪一步

15 对初态文件哈希一致。Single 0/15，H4 2/15，均为 flat 成功。完整 331 帧仅 3/30。Stage 8 原始分母永久独立，剩余 90 例不挪用。根据 [seed 历史](../day4-actionchunk-test/stage8/SEED_INVENTORY.json)，旧初态有专家复用，今后只作开发对照。

|H4 失败位置|L2|L3|首先检查|
|---|---:|---:|---|
|0 个动作完成，waypoint 未收敛|0|2|第一目标、末端误差、关节速度、姿态与超时轨迹|
|1 个动作完成，抓取区域拒绝|1|2|L2 为 selected，L3 为 prepared。核对实际命令和坐标系|
|12 个动作，pre-release held check failed|4|1|逐例分解 position、speed、orientation、attached、slot 和 anchor gap|

前五例在标准 Recovery release 前就失败，等待无法直接修复。后五例为 4216–4219、4316。摘要不含持握子项，不能推断是速度、锚点或 Fold CLOSE 主导。L1 另有三次 waypoint 失败。动作计数只说明已完成的前缀。按真实命令、接触和事件判定阶段。

## 执行顺序及停止规则

1. **E0 只读复核**。先做下方 CPU 检查，取得旧结果后检查五例持握子项及前五例失败动作。比对实际运行文件与当前源码。当前 h4_runner.py 的 SHA-256 为 27b895f2…，与 [Stage 7 报告](../day4-actionchunk-test/stage6/STAGE7_H4_L1DEV_RESULT.md) 记录的 488711ad… 不同。不能据此认定 Stage 8 运行了哪版。比对归档 code_files、脚本、app、资产及 [模型身份](../docs/ENVIRONMENT_IDENTITY.md)，说明差异后再上机。
2. **E1a 执行对照**。固定 H4、统计量、k=4、动作预算和每对初态。control 沿用原时序，wait 仅在 L2/L3 首次实际抓住后由 OPEN 造成脱离时，执行 240 步 settle 和 120 步无新控制的环境推进。检查 60 Hz、步数、逻辑和物理脱离，异常终止并保留部分记录。等待后再取 fold reference。[专家脚本](../day4-actionchunk-test/a5-rc8b-recovery-hold120-rc7-r2/app/a5_recovery.py) 的第 5 步是释放。旧 H4 第 2 块从第 5 步开始，等待本身不能改变块内已预测的第 6–8 步。记录等待前后顶点位移、实际 slot、两次抓取、持握通过、完整窗口和 accepted，按所有初态及确实触发等待的子集分别报告。若等候前已出现系统性差异，暂停查运行身份与非确定性。若仅持握或窗口改善，保留为机制线索。开发晋级要求困难档净增至少 1 次 accepted，后续 L1 全 5 对复跑不得净退步。
3. **E1b 重新观测与最终持握分开**。refresh 和 wait-refresh 在释放后丢弃块尾、重新预测，形成 2×2 对照。第 6 步起点超出旧训练分块，正式比较留到 E3。专家在最后 OPEN 前还进行 180 次 StableHold.tick，含关节控制与 block 跟随。若原始逐步记录指向末端速度或姿态不稳，再单独提议主动保持对照，记录干预，所有组用相同 gate。不可在 gate 失败后补救再判，不把控制器辅助归为纯 BC。锚点历史峰值超限时先查超限首帧，不能清零。
4. **E2 定向误差分析**。先用原 H4 在 val 的原分块起点按难度、块内偏移、Recovery/Fold CLOSE 输出每例 XYZ 欧氏误差、环绕 yaw 误差和夹爪命中。另在真实状态回放 prepared / selected 门限，专家目标误差不能代替区域判据。归档 val 仅有 14 个 CLOSE，其中困难轨迹只有 2 条，报告逐例及中位数，不用小样本调阈值。优先查首次接近与抓取，按失败证据决定是否继续 Fold CLOSE。候选依次为同预算 H4、仅目标 CLOSE 连续损失权重 ×2、仅加入由已执行抓放事件计算的阶段特征。训练按专家历史重建，部署只用已观测历史，禁用未来标签、真实目标或专家动作。先单因素，同数据、固定 500 更新、相同 batch 和训练随机种子 0/1/2，报告全部，用验证总损失选择各自 checkpoint。目标组配对 XYZ 中位误差降 ≥15%、夹爪命中不降、其他组误差恶化 ≤10% 仅为离线筛查。小组不足 5 条时先扩充独立验证，不据此选优。
5. **E3 滑窗**。可提前离线重建。原 [stride=4](../day4-actionchunk-test/stage6/rebuild_h4_data.py) 160 块，k=2 起点不受充分训练。新 stride=1 每一行作起点，保留原轨迹切分，只取当前观测，末尾 mask。50×7 + 20×12 = 590 窗，1940 个有效目标，420 个 PAD，train/val/test 385/94/111 窗。role 只供诊断。先固定 k=4 比 stride，再用同一新 checkpoint 在相同初态比 k=2/4，固定等待与刷新。报告每偏移有效目标数、重复权重、更新数、策略调用和耗时。新训练须独立实现数据断言、train-only 归一化和 masked 损失，旧训练脚本硬编码 104/26 块，不直接复用。旧权重的 k=2 只能作诊断。
6. **E4 按缺口增量采集**。若验证样本不足，先申请 L2/L3 各 5 条新验证轨迹，再按失败区域申请每档 10 条训练轨迹。预登记生成器、固定序列、尝试上限、有效初态规则、所有失败和专家通过率，不能只报告入选数据。训练前按完整 episode 和初态来源分组，跨集查 seed、初态文件及几何重复。比较增加数据前后同一方法、相同更新预算。独立测试在候选冻结后一次性运行，不用来调参。

## 评价与成本审批

沿用原 BC 7/12 动作上限、held、释放与退回、331 帧原时钟、几何稳定性、证据审计及异常规则。位置严格小于 L1 0.01 m、L2/L3 0.03 m，速度严格小于 0.1 rad/s，anchor gap ≤0.01 m，姿态、连接、slot 及原判定逻辑保持。缺失几何记 NA。策略失败计入分母，基础设施异常留档并暂停，不静默重试、换 seed 或剔除。完整批次前不下结论。

- 首次申请仅 E1a。按 config.json 的全部 10 个困难初态顺序，奇偶对交替 control/wait 先后，共 20 次串行，先核验第一对，计入原计划。旧 CSV 30 个目录时间跨度约 217.4 分钟，29 个间隔均值 7.50 分钟，粗估 2.5 GPU 小时，含启动与等待上限 4 小时。按实际单价 P/小时，预计 2.5P，封顶 4P。租价待确认。到上限停止，不以部分结果选优。无采集、无训练。
- 后续需逐批重新报价与批准。L1 回归 10 次约 1.25 GPU 小时。E1b 两个新增组共 20 次约 2.5 小时。E2 最多 9 个 500-update 拟合，先测一个 CPU 耗时再决定是否申请 GPU。E3 先 1 个滑窗配置 ×3 训练种子。采集按单次实测耗时与失败率重新估价，不套用评估耗时。
- 最终建议从未使用的新生成序列每档 20 对，原始 H4 与唯一冻结候选共 120 次，约 15 GPU 小时，另计初态生成。提前锁定种子清单和几何哈希，排除历史开发、专家、训练、验证、旧测试和父清单重合。主指标为三档等权 accepted 差，报告每档分子分母、配对胜负和 95% 分层配对 bootstrap 区间，精确双侧 McNemar 检验。工程验收建议总净增 ≥6/60、L2/L3 各净增 ≥1、L1 无净损失。区间含零时标明证据不足。此规模未保证统计功效，不用 Stage 8 的 2/15 作非配对门槛。

## 离线复现

仓库根目录，Python 3.10+、NumPy 和 GNU patch。独立配置、数据、运行副本、模型、结果均位于 stage11 下。prepare 仅在新目录生成 E1 开发副本，原评估与专家代码不变。不要在原 Stage 8 目录应用补丁。

```bash
python stage11/audit.py
python -m unittest discover -s stage11 -v
python stage11/prepare.py
python stage11/runtime/a5_bc_single.py --help
```

取得原始归档后再运行下列 CPU 命令。HELD_ROOT 是包含各次结果子目录的目录。SINGLE 是 holdingfix dataset_single.npz。H4 与 STATS 为原始 best_val.pt、stats.json，validate 另需匹配的 PyTorch。输入按 config.json 校验。训练集和旧测试集不参与验证打分。

```bash
python stage11/diagnose.py held "$HELD_ROOT"
python stage11/windows.py "$SINGLE"
python stage11/diagnose.py validate "$SINGLE" "$H4" "$STATS"
```

E1 的运行副本需显式指定 STAGE6_TRAINING、--repo-root、--app-dir、--initial-dir、--checkpoint、--stats、--policy h4、--execute-k 4、--arm、--policy-device cuda 与全新 --out-dir stage11/results/<batch>/<arm>-<seed>。先建立批次父目录，保存环境、配置、命令、实际代码哈希与运行顺序。目录已存在或身份不符即停。当前副本仅接受旧 H4 与开发初态。新训练及最终盲测另立清单和 PR。

本次已执行 CSV/JSON 审计、隔离生成、编译、CLI 帮助与 CPU 测试。调度和窗口测试使用仿真替身与合成数组。未取得完整 result.json、训练 NPZ 和模型，未执行真实权重推理、物理仿真或真实数据重建。
