# W14 v0.3 三组真实改动场景对比验证报告

## 总览对照表

| 场景 | 确认破坏 | 阶段③静态破坏数 | 阶段②候选数 | 同环境前后测试对比 |
|---|---:|---:|---:|---|
| 场景 1：参数契约破坏（位置参数改 kwonly + 新增必填参数） | True | 4 | 3 | `new_failure_evidence` |
| 场景 2：返回字段破坏（静态返回字典移除 discount 键） | True | 2 | 0 | `new_failure_evidence` |
| 场景 3：兼容重构（内部等价重构 + 可选仅限关键字参数） | False | 0 | 3 | `no_regression_in_executed_tests` |

---

## 场景 1：参数契约破坏（位置参数改 kwonly + 新增必填参数）

# Git Diff 变更影响审查报告

## 0. 比对范围与符号变更树
- **仓库路径**: `C:/Users/Administrator/AppData/Local/Temp/tmppkl95646/s1`
- **比对范围**: `range` | `old=454a50107c1fcdcbfde210a544a867c825fb2242 (454a5010)` -> `new=025d07db065728483cfa4839332c8eb24dd7f175 (025d07db)`
- **变更概况**: 文件 1 个（Python 1 个，+3 / -2）| 变更符号 2 个（新增 0 / 修改 2 / 删除 0 / 重命名 0）
- **扇出扫描范围**: 业务文件 3 个 / 测试文件 1 个

- **`[M] src/billing/pricing.py`**
  - `[modified/function]` `billing.pricing.build_receipt` (old=[old@454a5010:src/billing/pricing.py:4-6] -> new=[new@025d07db:src/billing/pricing.py:5-7])
  - `[modified/function/sig_changed]` `billing.pricing.calc_price` (old=[old@454a5010:src/billing/pricing.py:1-2] -> new=[new@025d07db:src/billing/pricing.py:1-3])

## 【破坏性变更风险】

- **[CONFIRMED][业务][contract_param_changed_to_kwonly]** [new@025d07db:src/billing/checkout.py:4] -> `billing.pricing.calc_price`: 调用点 [new@025d07db:src/billing/checkout.py:4] 传入了 2 个位置参数，但新签名 `(amount: int, *, discount: int=0, currency: str) -> int` 最多仅接受 1 个位置参数。
- **[CONFIRMED][业务][contract_required_param_added]** [new@025d07db:src/billing/checkout.py:4] -> `billing.pricing.calc_price`: 调用点 [new@025d07db:src/billing/checkout.py:4] 未传入必填仅限关键字参数 'currency=...'。
- **[CONFIRMED][测试][contract_param_changed_to_kwonly]** [new@025d07db:tests/test_checkout.py:5] -> `billing.pricing.calc_price`: 调用点 [new@025d07db:tests/test_checkout.py:5] 传入了 2 个位置参数，但新签名 `(amount: int, *, discount: int=0, currency: str) -> int` 最多仅接受 1 个位置参数。
- **[CONFIRMED][测试][contract_required_param_added]** [new@025d07db:tests/test_checkout.py:5] -> `billing.pricing.calc_price`: 调用点 [new@025d07db:tests/test_checkout.py:5] 未传入必填仅限关键字参数 'currency=...'。
- **[NEW_FAILURE_EVIDENCE]** 同环境前后对比确认新增失败证据（修改前 PASS -> 修改后 FAIL，测试: tests/test_checkout.py）。

## 【潜在隐患】

- `[HIGH][业务]` [new@025d07db:src/billing/pricing.py:6] -> `billing.pricing.calc_price`: 目标符号存在确定性契约变动（param_changed_to_kwonly, required_param_added），当前调用点含动态解包或需人工确认消费方式。
- `[MEDIUM][业务]` [new@025d07db:src/billing/checkout.py:7] -> `billing.pricing.build_receipt`: 目标符号发生 modified 变更（direct），可能产生逻辑行为或返回值语义波及。
- `[MEDIUM][测试]` [new@025d07db:tests/test_checkout.py:7] -> `billing.pricing.build_receipt`: 目标符号发生 modified 变更（direct），可能产生逻辑行为或返回值语义波及。

## 【建议补充验证】

- 运行候选相关测试（标注为候选，不代表已完整覆盖）: tests/test_checkout.py
- 优先人工复核阶段 ② 中标记为 HIGH 的候选调用点与签名/返回值消费逻辑。
- **测试探针结论 (`new_failure_evidence`)**: 同环境前后对比确认新增失败证据（修改前 PASS -> 修改后 FAIL，测试: tests/test_checkout.py）。

## 【未确认部分】

- 在已检查调用位置与已执行测试范围内，未发现破坏；其他运行时行为尚未确认

## 阶段 ①：引用了变更符号的位置（事实清单）

### 1.1 业务代码引用（共 3 处：直接 3 / 同名属性存疑 0）
- `[direct]` [new@025d07db:src/billing/checkout.py:4] -> `billing.pricing.calc_price` | `return calc_price(amount, discount)`
- `[direct]` [new@025d07db:src/billing/pricing.py:6] -> `billing.pricing.calc_price` | `total = calc_price(amount, discount=discount, currency='CNY')`
- `[direct]` [new@025d07db:src/billing/checkout.py:7] -> `billing.pricing.build_receipt` | `receipt = build_receipt(amount, discount)`

### 1.2 测试代码引用（共 2 处：直接 2 / 同名属性存疑 0）
- `[direct]` [new@025d07db:tests/test_checkout.py:5] -> `billing.pricing.calc_price` | `assert calc_price(100, 10) == 90`
- `[direct]` [new@025d07db:tests/test_checkout.py:7] -> `billing.pricing.build_receipt` | `assert build_receipt(100, 10)['discount'] == 10`
- **候选相关测试文件（非完整覆盖断言）**: `tests/test_checkout.py`

## 阶段 ②：候选受影响位置（共 3 处，尚未定性破坏）

- `[HIGH][业务]` [new@025d07db:src/billing/pricing.py:6] -> `billing.pricing.calc_price`: 目标符号存在确定性契约变动（param_changed_to_kwonly, required_param_added），当前调用点含动态解包或需人工确认消费方式。（建议：核对实参传递与返回值字段消费是否兼容新契约。）
- `[MEDIUM][业务]` [new@025d07db:src/billing/checkout.py:7] -> `billing.pricing.build_receipt`: 目标符号发生 modified 变更（direct），可能产生逻辑行为或返回值语义波及。（建议：结合变更 diff 与相关测试验证该调用路径行为是否符合预期。）
- `[MEDIUM][测试]` [new@025d07db:tests/test_checkout.py:7] -> `billing.pricing.build_receipt`: 目标符号发生 modified 变更（direct），可能产生逻辑行为或返回值语义波及。（建议：结合变更 diff 与相关测试验证该调用路径行为是否符合预期。）

## 阶段 ③：经调查确认存在破坏的位置（共 4 处）

- **[CONFIRMED][业务][contract_param_changed_to_kwonly]** [new@025d07db:src/billing/checkout.py:4] -> `billing.pricing.calc_price`: 调用点 [new@025d07db:src/billing/checkout.py:4] 传入了 2 个位置参数，但新签名 `(amount: int, *, discount: int=0, currency: str) -> int` 最多仅接受 1 个位置参数。
- **[CONFIRMED][业务][contract_required_param_added]** [new@025d07db:src/billing/checkout.py:4] -> `billing.pricing.calc_price`: 调用点 [new@025d07db:src/billing/checkout.py:4] 未传入必填仅限关键字参数 'currency=...'。
- **[CONFIRMED][测试][contract_param_changed_to_kwonly]** [new@025d07db:tests/test_checkout.py:5] -> `billing.pricing.calc_price`: 调用点 [new@025d07db:tests/test_checkout.py:5] 传入了 2 个位置参数，但新签名 `(amount: int, *, discount: int=0, currency: str) -> int` 最多仅接受 1 个位置参数。
- **[CONFIRMED][测试][contract_required_param_added]** [new@025d07db:tests/test_checkout.py:5] -> `billing.pricing.calc_price`: 调用点 [new@025d07db:tests/test_checkout.py:5] 未传入必填仅限关键字参数 'currency=...'。

---

## 场景 2：返回字段破坏（静态返回字典移除 discount 键）

# Git Diff 变更影响审查报告

## 0. 比对范围与符号变更树
- **仓库路径**: `C:/Users/Administrator/AppData/Local/Temp/tmppkl95646/s2`
- **比对范围**: `range` | `old=80b8c273249f3de82dc9aee8dc0ee29013c94650 (80b8c273)` -> `new=0001cf1d41237f815bc29faf95fee1e43ad5c7c7 (0001cf1d)`
- **变更概况**: 文件 1 个（Python 1 个，+1 / -1）| 变更符号 1 个（新增 0 / 修改 1 / 删除 0 / 重命名 0）
- **扇出扫描范围**: 业务文件 3 个 / 测试文件 1 个

- **`[M] src/billing/pricing.py`**
  - `[modified/function]` `billing.pricing.build_receipt` (old=[old@80b8c273:src/billing/pricing.py:4-6] -> new=[new@0001cf1d:src/billing/pricing.py:4-6])

## 【破坏性变更风险】

- **[CONFIRMED][业务][contract_return_dict_key_removed]** [new@0001cf1d:src/billing/checkout.py:7] -> `billing.pricing.build_receipt`: 调用点 [new@0001cf1d:src/billing/checkout.py:7]（消费位置 src/billing/checkout.py:8）通过下标访问了已被移除的返回字典键 'discount'，运行时将触发 KeyError。
- **[CONFIRMED][测试][contract_return_dict_key_removed]** [new@0001cf1d:tests/test_checkout.py:7] -> `billing.pricing.build_receipt`: 调用点 [new@0001cf1d:tests/test_checkout.py:7]（消费位置 tests/test_checkout.py:7）通过下标访问了已被移除的返回字典键 'discount'，运行时将触发 KeyError。
- **[NEW_FAILURE_EVIDENCE]** 同环境前后对比确认新增失败证据（修改前 PASS -> 修改后 FAIL，测试: tests/test_checkout.py）。

## 【潜在隐患】

- （当前未发现待进一步核查的潜在隐患项）

## 【建议补充验证】

- 运行候选相关测试（标注为候选，不代表已完整覆盖）: tests/test_checkout.py
- **测试探针结论 (`new_failure_evidence`)**: 同环境前后对比确认新增失败证据（修改前 PASS -> 修改后 FAIL，测试: tests/test_checkout.py）。

## 【未确认部分】

- 在已检查调用位置与已执行测试范围内，未发现破坏；其他运行时行为尚未确认

## 阶段 ①：引用了变更符号的位置（事实清单）

### 1.1 业务代码引用（共 1 处：直接 1 / 同名属性存疑 0）
- `[direct]` [new@0001cf1d:src/billing/checkout.py:7] -> `billing.pricing.build_receipt` | `receipt = build_receipt(amount, discount)`

### 1.2 测试代码引用（共 1 处：直接 1 / 同名属性存疑 0）
- `[direct]` [new@0001cf1d:tests/test_checkout.py:7] -> `billing.pricing.build_receipt` | `assert build_receipt(100, 10)['discount'] == 10`
- **候选相关测试文件（非完整覆盖断言）**: `tests/test_checkout.py`

## 阶段 ②：候选受影响位置（共 0 处，尚未定性破坏）

- （无待复核的候选受影响位置）

## 阶段 ③：经调查确认存在破坏的位置（共 2 处）

- **[CONFIRMED][业务][contract_return_dict_key_removed]** [new@0001cf1d:src/billing/checkout.py:7] -> `billing.pricing.build_receipt`: 调用点 [new@0001cf1d:src/billing/checkout.py:7]（消费位置 src/billing/checkout.py:8）通过下标访问了已被移除的返回字典键 'discount'，运行时将触发 KeyError。
- **[CONFIRMED][测试][contract_return_dict_key_removed]** [new@0001cf1d:tests/test_checkout.py:7] -> `billing.pricing.build_receipt`: 调用点 [new@0001cf1d:tests/test_checkout.py:7]（消费位置 tests/test_checkout.py:7）通过下标访问了已被移除的返回字典键 'discount'，运行时将触发 KeyError。

---

## 场景 3：兼容重构（内部等价重构 + 可选仅限关键字参数）

# Git Diff 变更影响审查报告

## 0. 比对范围与符号变更树
- **仓库路径**: `C:/Users/Administrator/AppData/Local/Temp/tmppkl95646/s3`
- **比对范围**: `range` | `old=4bfc8a3fcb7af0ff918959d024ed1071818e6acc (4bfc8a3f)` -> `new=649af459cf30d89129e4c6f6a02b30bf2ab5275d (649af459)`
- **变更概况**: 文件 1 个（Python 1 个，+3 / -2）| 变更符号 1 个（新增 0 / 修改 1 / 删除 0 / 重命名 0）
- **扇出扫描范围**: 业务文件 3 个 / 测试文件 1 个

- **`[M] src/billing/pricing.py`**
  - `[modified/function/sig_changed]` `billing.pricing.calc_price` (old=[old@4bfc8a3f:src/billing/pricing.py:1-2] -> new=[new@649af459:src/billing/pricing.py:1-3])

## 【破坏性变更风险】

- 在已检查调用位置与已执行测试范围内，未发现破坏；其他运行时行为尚未确认

## 【潜在隐患】

- `[HIGH][业务]` [new@649af459:src/billing/checkout.py:4] -> `billing.pricing.calc_price`: 目标符号签名变化（(amount: int, discount: int=0) -> int -> (amount: int, discount: int=0, *, floor: int=0) -> int），调用参数或返回值可能不兼容。
- `[HIGH][业务]` [new@649af459:src/billing/pricing.py:6] -> `billing.pricing.calc_price`: 目标符号签名变化（(amount: int, discount: int=0) -> int -> (amount: int, discount: int=0, *, floor: int=0) -> int），调用参数或返回值可能不兼容。
- `[HIGH][测试]` [new@649af459:tests/test_checkout.py:5] -> `billing.pricing.calc_price`: 目标符号签名变化（(amount: int, discount: int=0) -> int -> (amount: int, discount: int=0, *, floor: int=0) -> int），调用参数或返回值可能不兼容。

## 【建议补充验证】

- 运行候选相关测试（标注为候选，不代表已完整覆盖）: tests/test_checkout.py
- 优先人工复核阶段 ② 中标记为 HIGH 的候选调用点与签名/返回值消费逻辑。
- **测试探针结论 (`no_regression_in_executed_tests`)**: 已执行候选测试修改前后均通过（tests/test_checkout.py）；仅表示已执行测试未发现问题，不证明整体无影响。

## 【未确认部分】

- 在已检查调用位置与已执行测试范围内，未发现破坏；其他运行时行为尚未确认

## 阶段 ①：引用了变更符号的位置（事实清单）

### 1.1 业务代码引用（共 2 处：直接 2 / 同名属性存疑 0）
- `[direct]` [new@649af459:src/billing/checkout.py:4] -> `billing.pricing.calc_price` | `return calc_price(amount, discount)`
- `[direct]` [new@649af459:src/billing/pricing.py:6] -> `billing.pricing.calc_price` | `total = calc_price(amount, discount)`

### 1.2 测试代码引用（共 1 处：直接 1 / 同名属性存疑 0）
- `[direct]` [new@649af459:tests/test_checkout.py:5] -> `billing.pricing.calc_price` | `assert calc_price(100, 10) == 90`
- **候选相关测试文件（非完整覆盖断言）**: `tests/test_checkout.py`

## 阶段 ②：候选受影响位置（共 3 处，尚未定性破坏）

- `[HIGH][业务]` [new@649af459:src/billing/checkout.py:4] -> `billing.pricing.calc_price`: 目标符号签名变化（(amount: int, discount: int=0) -> int -> (amount: int, discount: int=0, *, floor: int=0) -> int），调用参数或返回值可能不兼容。（建议：核对调用点实参位置/关键字与预期返回值是否匹配新签名。）
- `[HIGH][业务]` [new@649af459:src/billing/pricing.py:6] -> `billing.pricing.calc_price`: 目标符号签名变化（(amount: int, discount: int=0) -> int -> (amount: int, discount: int=0, *, floor: int=0) -> int），调用参数或返回值可能不兼容。（建议：核对调用点实参位置/关键字与预期返回值是否匹配新签名。）
- `[HIGH][测试]` [new@649af459:tests/test_checkout.py:5] -> `billing.pricing.calc_price`: 目标符号签名变化（(amount: int, discount: int=0) -> int -> (amount: int, discount: int=0, *, floor: int=0) -> int），调用参数或返回值可能不兼容。（建议：核对调用点实参位置/关键字与预期返回值是否匹配新签名。）

## 阶段 ③：经调查确认存在破坏的位置（共 0 处）

- 在已检查调用位置与已执行测试范围内，未发现破坏；其他运行时行为尚未确认
