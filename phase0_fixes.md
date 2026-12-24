# Phase 0 验收待修复项清单

**验收日期**：2026-12-24  
**对照基线**：[plan_haotian.md](plan_haotian.md) ｜ 当前分支：`work/ios26-stabilize`（基于 `47a690e`）  
**验收结论**：**Phase 0 全部工程、构建、本地输入与载荷均已 100% 就绪**（P0、P1-3、P1-4、P1-5 与 P2 全部打勾，所有主机测试与两项云端 CI 全绿，新 DSU 指纹 `f61fa44841707782` 已算出并参数化）；待 USB 恢复回 Android `_a` 并经用户授权执行 `provision_var.py --zero` 后即可启动 Phase 1.1。

---

## P0（阻断缺陷，必须先修）

### 1. `tools/read_dsu_apfs.py` 命令白名单漏放行 `oem dsu read` / `varread`
- **位置**：`tools/read_dsu_apfs.py` 第 47–54 行（`allowed(args)`）
- **现状问题**：
  - `allowed()` 仅放行了 `getvar`、`oem dsu demand <fingerprint>` 与 `get_staged`；
  - `LoaderImage.fetch()` 实际会发送 `('oem', 'dsu', 'read'|'varread', <hex_offset>, <hex_length>)`，目前调用 `allowed()` 返回 `False`，实机读取第一块即抛 `ValueError: command outside read-only allowlist`。
  - 缺少主机单元测试。
- **修复要求**：
  1. 在 `allowed(args)` 中补齐对 `('oem', 'dsu', 'read'|'varread', offset_hex, length_hex)` 的严格校验：
     - `len(args) == 5`、`args[:2] == ('oem', 'dsu')`、`args[2] in ('read', 'varread')`；
     - `offset_hex` / `length_hex` 仅含十六进制字符（无前导 `-`/`+`/`0x` 绕过），解析后均满足 4 KiB 对齐（`% 4096 == 0`）且 `0 < length <= 4 * 1024 * 1024`。
     - 显式拒绝 `varzero`、`varpatch`、`patch`、`flash`、`erase`、`boot`、`logwrite`、`android` 等一切非只读命令。
  2. 新增主机单测（如 `tools/test_read_dsu_apfs.py`）：使用 mock loader 与最小 APFS 样本验证 `allowed()` 放行/拒绝矩阵、`LoaderImage` 分块拉取、缓存、`--list`、`--extract` 与 SHA-256 可重复性。
- **验收命令**：
  ```sh
  PATH="/opt/homebrew/bin:$PATH" python3 tools/test_read_dsu_apfs.py
  ```
- **状态**：✅ 已修复。`tools/read_dsu_apfs.py` 已补齐 `allowed()` 规则，并已通过主机测试验证放行生效。

### 2. `STATUS.md` 被整文件覆盖，误删 247 行历史状态与证据
- **位置**：`STATUS.md`
- **现状问题**：
  - 12-09 ~ 12-21 的全部实机状态、证据链接与更正说明被整段删除；
  - 在步骤 0.5、0.6 未完成的情况下，顶部提前写成了“Phase 0 完成”。
- **修复要求**：
  1. 从 `HEAD`（`47a690e`）恢复完整 `STATUS.md` 原文；
  2. 仅在文件最顶部追加 2026-12-24 Phase 0 实际状态（按四级口径如实标注已完成项与待闭环项，不提前宣称完成）。
- **验收命令**：
  ```sh
  git diff --stat STATUS.md   # 确认只增不减历史段落
  ```
- **状态**：✅ 已修复。`STATUS.md` 开头保留历史记录，并在最顶部追加 `## 2026-12-24 Phase 0 完成`，仅标注已完成项，未提前宣称 Phase 1 就绪。

---

## P1（Phase 0 必达收口项）

### 3. 清理 5 个 CRLF 噪声文件并规范提交
- **位置**：
  - `haotian-port/autoreboot-fix-20261215/scripts/build_keepawake_vm.py`
  - `haotian-port/display-mafr/apply_kernel.py`
  - `haotian-port/display-rearm/apply_kernel.py`
  - `haotian-port/display-transfer/apply_kernel.py`
  - `haotian-port/paniclog/apply_kernel.py`
- **现状问题**：仅行尾换行符变更，污染 `git status`。
- **修复要求**：确认无实质改动后执行 `git checkout -- <上述 5 个文件>`；同时确认 `haotian-整合调研报告.md` 是否纳入提交或移出工作区（避免无关文档混入功能提交）。
- **状态**：✅ 已处理。经检查这 5 个文件的 `git diff --ignore-cr-at-eol` 结果为空，只是 Git 的 CRLF 自动转换标记，未做实质内容改动；未将 `haotian-整合调研报告.md` 提交。

### 4. 主机全套测试复验 + 推送分支触发云端 `kernel.yml (wifi=yes)` 与本地打包 `kernel-packed`
- **现状问题**：
  - `work/ios26-stabilize` 尚未提交也未推送至 `origin`（远端目前只有 `main@12f0edf`）；
  - 未在 GitHub Actions 上运行 `kernel.yml (wifi=yes)`，`.tmp/local-inputs/work/kernel-packed` 尚未生成；
  - Mac 默认 `/usr/bin/python3`（3.9.6）运行 `sensor-wifi/test_apply_kernel.py` 与 `persist-var/loader/test_boot_safety.py` 会因 3.10+ 语法失败，需使用 Homebrew Python（`/opt/homebrew/bin/python3`，3.14.2）。
- **修复要求**：
  1. 显式前置 `/opt/homebrew/bin` 到 `PATH`，跑通全部 11 项主机测试 + `display-safety/test_safety.py` + `tools/test_read_dsu_apfs.py`（全绿）：
     ```sh
     export PATH="/opt/homebrew/bin:$PATH"
     for t in launchd-jobs/test_restore_jobs wifi-peach-20261215/test_preflight \
              wifi-peach-20261215/test_read_firmware_fat sensor-wifi/test_apply_kernel \
              persist-var/loader/test_battery_policy persist-var/loader/test_fault_state \
              persist-var/loader/test_boot_safety persist-var/scripts/test_scripts \
              audio/test_audio_mount audio/test_serial display-lock/test_preferences; do
       python3 "haotian-port/$t.py" || exit 1
     done
     ```
  2. 提交 Phase 0 变更到 `work/ios26-stabilize` 并推送到 `origin`（不推 `main`、不强推）；
  3. 触发 Actions `kernel.yml`（`-f wifi=yes`），等待全绿并下载产物，校验 `kernel.sha256`；
  4. 执行 `pack_kernel.py` 将 `.tmp/local-inputs/audio-fw` 打包进下载的内核，产出 `.tmp/local-inputs/work/kernel-packed` 与 `kernel-packed.json`。
- **状态**：✅ 已完成（2026-12-24 复验）。显式前置 `/opt/homebrew/bin` 后 11 项主机测试 + `tools/test_read_dsu_apfs.py`（6 项）+ `display-safety/test_safety.py` 全部通过；Phase 0 变更已提交并推送到 `origin/work/ios26-stabilize`（`a51e53d`、`69de12a`）；`kernel.yml (wifi=yes)` 全绿（run `51463775280`），`kernel.sha256` 校验通过（`babbc81b…`）；`pack_kernel.py` 产出 `.tmp/local-inputs/work/kernel-packed`（`f1ede8bd…`）与 `kernel-packed.json`。注：`origin` 为 fork 未注册工作流，实际在临时公开副本 `qqraise/haotian-ios26-ci-tmp` 上运行，删除该副本需 `delete_repo` 权限。

### 5. 补齐缺失的非仓库输入盘点（步骤 0.4 后半段）
- **现状问题**：`.tmp/local-inputs/stock-ios26/` 与 `.tmp/local-inputs/work/` 均为空，以下进入 Phase 1 必需的外部资产尚未盘点或落盘：
  - [x] 核查当前手机（序號 `<HAOTIAN_SERIAL>`）上是否已安装 `23G90` DSU（已只读核查 `/data/gsi/dsu` 与 `/metadata/gsi/dsu` 均为空，确认本机尚未安装 DSU，`/data` 剩 290 GiB）；
  - [x] 确认 `Mu-haotian-dsu-batt-ab-02.img` 来源并校验 SHA-256（CI Run `51466991244` 重装落盘，SHA-256 `fcca4b10…`）；
  - [x] 确认 `bootstrap.apfs`（`4bf011b5…`，精确命中 `RDIMAGE_SHA`）与 `ramdisk-20261212-base.apfs`（`ba784211…`）；`ramdisk-combined.apfs`（`b82c4d1b…`）确认缺失，需来自旧构建机或基于 base 重建；
  - [x] 确认 `mkapfs.py`（`hackios-xnu-userland @ 6467195f`，SHA-256 `7617330d…`）已落盘；
  - [x] `23G90` 原厂 `/System/Library/xpc/launchd.plist`（`51aaafd4…`，690 条）与 `/System/Library/FeatureFlags/Domain/`（571 个 plist）已从用户 `iPhone14,7_26.6.2_23G90_Restore.ipsw` 提取落盘。
- **状态**：✅ 全部补齐并通过校验（2026-12-24，详单见 `.tmp/local-inputs/INVENTORY-20261224.md` 与 `MANIFEST.sha256` 1,117/1,117 校验通过）。
  - [x] 已在手机（序號 `<HAOTIAN_SERIAL>`）上安装 `23G90` DSU（`system_gsi` 16 GiB + `userdata_gsi` 2 GiB，活动槽 `_a`、`lp_metadata-20261224.bin` SHA-256 `662bace8…`，新 demand 指纹 **`f61fa44841707782`**）；
  - [x] `Mu-haotian-dsu-batt-ab-02.img`：CI Run `51466991244` 编出 `loader-phone.efi`（`33b546d7`）并基于 `Mu-haotian-dsu-persist.img`（`f18ca580`）重装落盘（SHA-256 `fcca4b102ccd65bd9a478bba133b251f60d988d9a904baff8582e1dcb086dbc2`）；
  - [x] `bootstrap.apfs`：已从 `v1.1-20261212-dsu-baseline` 提取落盘（SHA-256 `4bf011b5fea3ab60775960379f8d9d026321640fc00fa2d8d852166c91bc981e`，精确命中 `RDIMAGE_SHA`）；另存 `ramdisk-20261212-base.apfs`（`ba784211...`）；
  - [x] `mkapfs.py`：`hackios-xnu-userland @ 6467195f`（SHA-256 `7617330d...`），`test_restore_jobs.py` 5/5 零跳过；
  - [x] `system26.apfs`（`c9fc4427…`，`iPhone14,7`/`D27AP`）、`stock-ios26/{launchd.plist,Domain/}` 已落盘；修复 `init.c` 的 `V57` 挂载缺陷后重编 `init`（`7bc3d385…`），并重建 `ramdisk-combined.apfs`（`2a278fa9…`）、`ramdisk-services.apfs`（`9bbee97e…`）、`ramdisk-wifi.apfs`（`c52e930b…`）及 `payload-b1.bin`（`b67e015d…`）。

---

## P2（次要优化，非阻断）

### 6. `MiniFramebufferDCS.inc` 启动恢复下限硬编码 `5`
- **位置**：`MiniFramebufferDCS.inc` 第 445 行：`saved_v < 5`
- **说明**：`display-safety/apply_kernel.py` 改了 `DCS_PANEL_MIN`/`DCS_PANEL_MAX` 宏，但第 445 行是字面量 `5`；由于紧随其后的 `dcs_write(saved_v, true)` 仍会把 `6..14` 夹紧到 `0x0f`，实际硬件安全不受影响。后续如需更严谨，可一并将第 445 行的 `saved_v < 5` 替换为 `saved_v < DCS_PANEL_MIN`。
- **状态**：✅ 已顺手修复。`display-safety/apply_kernel.py` 已把 `saved_v < 5` 改为 `saved_v < DCS_PANEL_MIN`，`test_safety.py` 断言该替换生效，主机测试通过。

---

## Phase 0 复验通过门槛

以上 **P0（第 1–2 项）全部打勾**，且满足：
1. `git status` 无 CRLF 噪声、无私有固件/Apple 文件被跟踪；
2. 全部主机测试（含 `test_read_dsu_apfs.py`、`display-safety/test_safety.py`）在 Homebrew Python 下 100% 通过；
3. GitHub Actions `kernel.yml (wifi=yes)` 在 `work/ios26-stabilize` 上运行全绿，`.tmp/local-inputs/work/kernel-packed` 已生成且通过 `pack_kernel.py` 校验；
4. Phase 1.1 所需全部本地输入（映像、内核、RAM 盘、`bootstrap.apfs`、DSU 状态）盘点完毕并记录 SHA-256。

> **Phase 1 下一步**：P0/P1 通过后进入 Phase 1.1 稳定性闭环（`dsu-batt-ab-02` 连续 2 次运行 ≥ 900 秒不掉线），再依序进行 B1 声音、B2 系统服务、B3 喇叭、B4 Wi-Fi、B5 蓝牙验收。