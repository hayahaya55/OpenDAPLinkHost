# OpenDAPLinkHost

基于 **PySide6 (Qt 6)** 和标准 **ARM CMSIS-DAP / ADIv5** 协议从零编写的开源烧录调试上位机。

## 主要功能
- **标准 CMSIS-DAP v1 HID 直连（免第三方驱动/依赖）**：通过 Windows `SetupAPI` / `hid.dll` (`ctypes`) 直接枚举并通信，实现 `DAP_Info` / `SWD` / `MEM-AP` / `DHCSR` / `AIRCR` 与 CMSIS `.FLM` SRAM 算法调用。
- **内置 `[SIM]` 离线模拟调试器**：无需插拔硬件即可完整测试连接、擦除、查空、下载、校验、回读与 Option Bytes 编辑流程。
- **三栏式现代化 Qt 6 UI**：
  - 左侧：常用芯片收藏夹、快速搜索、厂商→系列→型号级联选择、芯片与算法信息卡
  - 中央多标签页：Hex/ASCII 内存视图（含 Firmware vs Readback Diff 高亮）、Option Bytes JSON Schema 编辑器、CMSIS `.FLM` 算法分析器（含 **SRAM 布局可视化与 `ramfree` 溢出保护**）、固件合并工具（重叠检测 + HEX/BIN 导出）、彩色运行日志
  - 右侧：调试器与 SWD/JTAG 参数、固件拖放加载（CRC32/MD5/SHA256）、下载选项、烧录操作按钮组
- **内置全量多厂商官方 CMSIS 芯片库与 `.FLM` 算法（3,095 颗芯片 / 593 个官方 `.FLM`，随单文件 EXE 打包）**：开箱即用，支持关键词模糊自动补全查找，无需拷贝后重新导入：
  - **STM32（意法半导体）**：1,761 颗 / 166 个 `.FLM`（F0/F1/F2/F3/F4/F7/G0/G4/H7/L0/L1/L4/L5/U5/WB/WL 全系列）
  - **GD32（兆易创新）**：391 颗 / 30 个 `.FLM`（C10x/E10x/E23x/E50x/F10x/F1x0/F20x/F30x/F3x0/F4xx/L23x/W51x）
  - **AT32（雅特力）**：379 颗 / 165 个 `.FLM`（A403A/A423/F011/F402/F403/F403A/F405/F406/F407/F408/F413/F415/F421/F422/F423/F425/F426/F435/F437/F45x/F490/F6221/L021/M412/M416/WB415）
  - **MM32（灵动微）**：158 颗 / 37 个 `.FLM`（F0010/F003/F0130/F0140/F0270/F031/F032/F103/F3270/L0/L3/P0/SPIN/W0/W3）
  - **HC32（小华半导体）**：126 颗 / 37 个 `.FLM`（F003/F005/F030/F072/F115/F120/F17X/F19X/F334/F448/F451/F452/F460/F472/F4A0/L07X/L110/L130/L136/L15/L17X/L19X/M120）
  - **PY32（普冉半导体）**：88 颗 / 83 个 `.FLM`（F0xx/F4xx/E4xx/L0xx/Mxxx/T0xx，含 OPT/OTP）
  - **HK32（航顺半导体）**：67 颗 / 16 个 `.FLM`（HK32F030xMxx / HK32F103xxxxA）
  - **NXP（恩智浦）**：59 颗 / 24 个 `.FLM`（Kinetis K20/K60/KLxx）
  - **BAT32（中微半导体）**：31 颗 / 20 个 `.FLM`（A237/A239/A279/G133/G135/G137/G139/G157/G179/WB35）
  - **Nordic**：19 颗 / 12 个 `.FLM`（nRF51/nRF52 系列）
  - **CH32（南京沁恒）**：11 颗 / 2 个 `.FLM`（CH32F2xx，含 OPT）
  - **Raspberry Pi**：1 颗 / 1 个 `.FLM`（RP2040）
  - 需手动导入（暂未找到公开官方直链）：`MM32F0020B`、`HK32F005x6`、`CH32F103C8T6`、`ACM32G103CCT6`。手动导入的 `.FLM` 会自动复制到 EXE 同目录 `flm/` 下并以相对路径记录。
- **亮色 / 深色主题与中英文切换**，自动持久化到 EXE 同目录 `open_daplink_host.ini`。

## 运行方式
```powershell
cd d:\fomicro\focusone\code\DAPLinkUtility\OpenDAPLinkHost
C:\Users\LCJ\AppData\Local\Programs\Python\Python312\python.exe app.py
```

## 打包为单文件 EXE
双击运行 `build_exe.bat`（使用 `OpenDAPLinkHost.spec` 将 `data/`（含 `chips.json`、`option_bytes/*.json` 与全部 `flm/`）一并打包进 `dist\OpenDAPLinkHost.exe`）。
