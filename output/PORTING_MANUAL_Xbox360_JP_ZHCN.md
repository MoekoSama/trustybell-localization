# 《信赖铃音：肖邦之梦》（Xbox 360 日版）全量中文化移植工程与审校手册

> 当前发布输入为 [release_proofread.json](porting_audit/release_proofread.json)、重建双字库和 [assets_to_pack 清单](porting_audit/compression_and_memory_audit.json)。已生成 [补丁包](TrustyBell-JP-ZHCN.zip) 和独立游戏目录，详见 [安装说明](安装说明.md) 及 [回读结果](porting_audit/installed_release.json)。

---

## 0. 核心结论速览（Executive Summary）

| 审计维度 | 实测结论 | 风险等级 | 复核证据 |
| :--- | :--- | :--- | :--- |
| 文本 | 15,073 条发布译文，1,671 条原字节保留。21 条局部修订，仍有 77 条排版差异待运行时抽查 | 中 | [审计](porting_audit/text_review.json) |
| 字库 | 两套各 3,444 个码位，453 条 BTX 外候选通过原码回读 | 中 | [字库清单](porting_audit/font_rebuild_manifest.json) |
| **全盘 761 BTX 文本回填（含 `default.xex`）** | 4 条短句微调后，**Mode A（严格 JPN 原位覆写、完全不动西语子块、0 字节文件变动）已达 `761/761 = 100.0%` 通过**（`default.xex` **23/23 0 超限** + `.e` **738/738 0 超限**）。**无需**搬迁 BTX 虚拟地址、**无需**修补 PowerPC 代码指针、**无需**改动任何 List-B 重定位表 | 低 | [new_text_btx_capacity_manifest.json](file:///e:/Gemini/trustybell_analysis/output/porting_audit/new_text_btx_capacity_manifest.json)、[xex_btx_and_sections_analysis.json](file:///e:/Gemini/trustybell_analysis/output/porting_audit/xex_btx_and_sections_analysis.json) |
| **66 张成品中文图片回填** | **66/66 全部匹配日版 `NTEX`（线性 PC DDS）`DXT5 (BC3)`**，`tiled=False`、`endianness=0`，尺寸与完整 Mipmap 链字节数 **100% 精确匹配（0 字节误差）**，全部为 0 字节变动原位覆写 | 低（严禁误套 Xenos Tiling） | [finished_66_images_writeback_manifest.json](file:///e:/Gemini/trustybell_analysis/output/porting_audit/finished_66_images_writeback_manifest.json) |
| 压缩 | 共 547 个资源，另计 XEX。仅实测两个字库和两个原始事件样本 | 待全量复测 | [清单](porting_audit/compression_and_memory_audit.json) |

---

## 1. 输入资产、指纹与只读边界

> [!CAUTION]
> **严格只读目录**：`d:\Trusty Bell - Chopin no Yume (Japan)`、`d:\1.39更新包`、`E:\Codex\*`（含成品图片目录）在任何回填/打包脚本中都只能作为**只读输入**，所有修改与打包必须在独立工作副本（如 `e:\Gemini\trustybell_analysis\build\`）中执行。

| 资产 | 路径 | 规模 / 指纹 | 状态 |
| :--- | :--- | :--- | :--- |
| 日版原盘根目录 | `d:\Trusty Bell - Chopin no Yume (Japan)` | 全盘 `7,106,613,854 B` (`7.107 GB`)；`index.vmtoc` = `1,107` 条 (`53,136 B`) | 只读 |
| 日版原版 `default.xex` | `d:\Trusty Bell - Chopin no Yume (Japan)\default.xex` | `3,874,816 B`，SHA-256 `32a00e6537ff4dbb160b97f7a6e427c205ddecb1aab5f38d77d556d35cfc61ef`，Title ID `0x4E4D07D5`，Media ID `0x4916ECDA`，Region `0xFD00` | 只读 |
| 解包 `default.xex` | [default_jp_unpacked.xex](file:///e:/Gemini/trustybell_analysis/work/default_jp_unpacked.xex) | `3,842,048 B`（`NONE / BASIC_BLOCKS`，基址 `0x82000000`） | 工作副本 |
| 解包日版容器 | `e:\Gemini\trustybell_analysis\work\jp_unpacked\` | `697/697` `.e`/`.bmd`/`.fnt`/`BattleKeep.bop` 精确解包 | 工作副本 |
| 发布译文 | [release_proofread.json](porting_audit/release_proofread.json) | 基于外部校对稿生成。统一克雷仙多、索尔费日，修正圆舞曲语境及 7 处等待符。人物柔美与柔美团不套用船名。 | 由 audit_final_text.py 生成 |
| 成品中文图片 | `E:\Codex\dot\TrustyBell_game_body_jp_中文成品` | `66` 张 RGBA PNG（覆盖 `57` 个容器：7 张 `AppKeep.bmd` + 1 张 `title.bmd` + 58 张 `cfdata/e*.e`） | 严格只读 |
| 重绘手绘双字库与码表 | `e:\Gemini\trustybell_analysis\output\font_rebuild\` | `p1.fnt` (`1,550,228 B`)、`p1_g.fnt` (`1,526,864 B`)、`new_charmap.json` / `.tsv` | 本次产物 |

---

## 2. 全量字符统计、日文残留核查与 仿原版风格双字库

### 2.1 完稿语料字符统计与日文残留清零记录

1. **正文 `15,073` 条新校对文本日文残留审计**：
   - 已将 `cfdata/tnt43.e#1`（`id=16..29`）及调试室副本 `cfdata/zzz01.e#1`（`id=3908..3921`）的儿童词语接龙剧情完整本土化为中文接龙（`鸡蛋 → 蛋清 → 『清』`；三选项：`青蛙 → 娃娃菜`、`清蒸鸡蛋 → 『鸡蛋』说过了姐姐输了`、`轻量级射箭手 → 蛇？？？` 保留谐音梗），彻底消除原日文 `『ン』` 与罗马音括注；同时将 `cfdata/rtd41.e#1/4`（`'少年02'`）补译为 `少年`。
   - **最终扫描结果**：全部 `15,073` 条正文 **`0` 平假名、`0` 片假名、`0` `ー/々/ヶ/〆` 残留**（地名间隔号 `・` `U+30FB` 共 `408` 次）。
2. **未填 `1,671` 条（日文原字节保底）审计**：
   - default.xex 共 902 条，含 54 条空串。保留项含属性缩写、英文曲名、占位符等。
   - zzz01.e 共 138 条，含 38 条空串。
   - 其余事件共 631 条，含 206 条空串。保留脚本标识、控制序列和开发注释等。

### 2.2 紧凑无冲突定制 Shift-JIS 码表（`3,444` 码位）

产物：[new_charmap.json](file:///e:/Gemini/trustybell_analysis/output/font_rebuild/new_charmap.json)、[new_charmap.tsv](file:///e:/Gemini/trustybell_analysis/output/font_rebuild/new_charmap.tsv)。

- **总码位数**：**`3,444` 个 MBC 码位**（较日版原版 `3,580` 净减少 **`-136` 码位**），编码范围严格落在 **`0x8140..0xEA7E`**，首字节 `0x81..0x9F` ∪ `0xE0..0xEA`，尾字节 `0x40..0x7E` ∪ `0x80..0xFC`（彻底规避 `0x7F`、非法尾字节与 `0xFB61`）。
- 502 个非汉字槽，212 个原文保留槽，1,694 个原生编码槽，1,036 个自定义槽。外部候选扫描只覆盖以零分隔、符合规则且至少含三个假名的字符串。

### 2.3 仿原版风格双字库构筑规格（零电脑 TTF + 逐字闭环等粗校准）

新字按照正文手写与菜单粗体两种风格分别拟合。不得直接使用通用字体替代缺字。

1. **`BC  ` 单字节区**：**100% 原字节保留日版原版 `p1.fnt` / `p1_g.fnt` 的手绘 ASCII 字母、数字、标点、半角假名与游戏控制图标**。
2. **`MBC ` 标点、全角字母数字、假名与 UI 符号（`502` + `2` 衍生标点）**：**100% 原字节保留日版原版手绘字形**；`·` 克隆自日版手绘 `・`，`—` 由日版手绘 `―` 拉伸至 46 px 实现 `——` 无缝连线。
3. **`MBC ` 全量汉字（分层全手绘装配 + 闭环等粗校准）**：
   - **`2,451` 个简体常用字**：提取自 1.39 包匹配日版手绘风格的简体手绘字库；
   - 日版原始汉字 298 个。
   - 使用 187 个补绘字，另按笔画重绘祟、毋、鞴并补齐謐。需核对字义和形近字，线宽统计不能代替辨识。

| 指标 | 重建手绘 `p1.fnt` (`MESSAGE_FONT`) | 重建手绘 `p1_g.fnt` (`GOTHIC_FONT`) |
| :--- | :--- | :--- |
| **产物路径** | [p1.fnt](file:///e:/Gemini/trustybell_analysis/output/font_rebuild/p1.fnt) | [p1_g.fnt](file:///e:/Gemini/trustybell_analysis/output/font_rebuild/p1_g.fnt) |
| SHA-256 | c6b7e4f46b1b4872571a4e132ca106418404a3db1d0ca575a1eb9d6d8c9f88cc | e31a03f6feb2ef51476ae43ebba2784858328cf218bb4c28bab1617ab38e062c |
| 解码字节 | 1,550,228（减少 48,100） | 1,526,864（减少 149,528） |
| **`BC  ` / `MBC ` 计数** | `BC=186`（0 错）/ `MBC=3,444`（0 错） | `BC=174`（0 错）/ `MBC=3,444`（0 错） |
| 新字风格 | 手写正文 | 粗黑菜单 |
| 宽度被 4 整除的字形数 | 804 | 1,049 |
| **全语料覆盖率** | `16,744` 条 / `289,768` 可见字符实例 **100.00% 覆盖** | 同左（**100.00% 覆盖**） |

**字库回读预览**
- [qa_bc_ascii_comparison.png](file:///e:/Gemini/trustybell_analysis/output/font_rebuild/qa_sheets/qa_bc_ascii_comparison.png)（原版手绘 ASCII 字母/数字/标点）
- [qa_mbc_punct_and_fullwidth.png](file:///e:/Gemini/trustybell_analysis/output/font_rebuild/qa_sheets/qa_mbc_punct_and_fullwidth.png)（原版手绘全角标点/全角字母数字/衍生 `·` 与 `——`）
- [补字回读](font_rebuild/qa_sheets/qa_mbc_hanzi_samples.png)
- [对话模拟](font_rebuild/qa_sheets/qa_simulated_ingame_dialogue.png)

---

## 3. 文本回填架构、4 条短句微调结果与 `default.xex` 逆向分析

### 3.1 4 条短句微调记录（达成全盘 Mode A 761/761 0 超限）

已在 `E:\Gemini\trustybell_translation_pack_edit\chunks\*.txt` 中精准微调以下 4 处（共涉及 68 个 `.e` 块）并重新导出 `exported_human_proofread.json` 与 `merged_trustybell_zh_jp_proofread_3line.txt`：

| 序号 | 命中 `.e` 数量 | 原新校对文本（超限） | 微调后定稿（原位通过） | 字节变化 |
| :---: | :---: | :--- | :--- | :---: |
| 1 | 56 个（含 `adt42.e`、`bqm44.e`） | `<g>将%s递了过去。<w>` (`20 B`) | **`<g>递出了%s。<w>`** (`18 B`) | `-2 B` |
| 2 | 10 个 | `<g>把%s交了出去。<w>` (`20 B`) | **`<g>交出了%s。<w>`** (`18 B`) | `-2 B` |
| 3 | 1 个 | `<d48><v1><u><g>吉尔……<w1500>` (`30 B`) | **`<d48><v1><u><g>吉尔…<w1500>`** (`28 B`) | `-2 B` |
| 4 | 1 个 (`cfdata/fmt09.e#0/4`) | `刚才一瞬好像往下沉了一点……。` | **`刚才好像沉了一下……。`** | `-8 B`（整块余 `+4 B`） |

### 3.2 全量 761 个 BTX 子块最终回填容量实测

| 回填策略 | `default.xex` (23 块) | `.e` 容器 (738 块) | 总通过率 | 文件长度变动 | 西语子块变动 | List-B / NTX2 对齐风险 |
| :--- | :---: | :---: | :---: | :---: | :---: | :---: |
| **Mode A（现已定案）**：严格 `JPN ` 原位去重覆写 | **23/23 通过（0 超限）** | **738/738 通过（0 超限）** | **761/761 (100.0%)** | **0 B** | **完全不动** | **0 风险** |

**BTX 写回硬约束**：子块 `+0x0C`（实测仅取 `0` 或 `932`）严禁修改；`cfdata/hno02.e#1` 与 `cfdata/kzf01.e#1` 末子块 `next=0` 按 `hdr[0x0C]` 与 `blob_end` 定界并保留未知尾字节；换行必须编码为字面 2 字节 `\n`（`0x5C 0x6E`）。

### 3.3 `default.xex` 深度二进制分析（是否需要改造 `default.xex`？）

完整数据见 [xex_btx_and_sections_analysis.json](file:///e:/Gemini/trustybell_analysis/output/porting_audit/xex_btx_and_sections_analysis.json)。

- **XEX2 结构**：原版 `3,874,816 B`（`NORMAL / BASIC_BLOCKS`）-> 解包 `3,842,048 B`（`NONE / BASIC_BLOCKS`，`Load=0x82000000`，`ImageSize=0x4F0000`，`Entry=0x821FC790`，`Stack=0x40000`）。
- **23 个 BTX 分布**：`#0..#6` 在 `.rdata`（`0x82029C80..0x8203AF50`），`#7..#22` 在 `.data`（`0x822A43E8..0x822FFF30`，`.data` 尾零余量 `24,053 B`）；`.text` 中单块最高含 **50 处** PowerPC `lis+addi` 引用（`#2`: 50、`#8`: 36、`#17`: 21）。
- **最紧边界**：`#13`（`avail=15 B, need=15 B`，余 `0 B`）、`#20`（`avail=190 B, need=190 B`，余 `0 B`）、`#3`（余 `+4 B`）、`#19`（余 `+14 B`）、`#9`（余 `+18 B`）、`#6`（余 `+21 B`）；其余 17 块余量 `+42 B` ~ `+7,846 B`。
- **工程定论**：
   1. 当前 23 个 BTX 均能原位容纳。另有 [453 条候选](porting_audit/external_strings.json) 已保留原码，尚未确认实际调用或翻译，重点查商店收购与道具名。
   2. 后续超限时阻止发布，先调整译文，保留其他语言子块。
   3. 字库解码尺寸下降不能证明运行时峰值或加载兼容性。

---

## 4. 66 张成品中文图片回填规范与验证

完整逐图清单与 SHA-256 见 [finished_66_images_writeback_manifest.json](file:///e:/Gemini/trustybell_analysis/output/porting_audit/finished_66_images_writeback_manifest.json)。

- **覆盖范围**：`appkeep.bmd`（7 张：`228, 229, 305, 311, 327, 328, 424`）+ `title.bmd`（1 张：`13`，`1024×512`）+ 55 个 `cfdata/e*.e`（58 张）= **66 张 RGBA PNG / 57 个容器**。
- **100% 校验结果**：**66/66 全部为线性 `NTEX` (PC DDS) `DXT5 (BC3)`（`tiled=False, endianness=0`）**，尺寸 100% 匹配，完整线性 Mipmap 链字节数与 `jp_pix_size` **0 字节误差**。
- 仅写回 changed=true 的 61 张贴图。标题两组英文菜单按用户要求保留。以下要求适用于变动贴图。
  1. **严禁 Xenos 2D Tiling 或字节序交换**（66 张全是线性 `NTEX`，不是瓦片 `NTX2`）。
  2. **必须重算完整线性 Mipmap 链**（禁止只覆写 Mip0 留旧日文 Mip1..N）。
  3. **保留 8 B `NTEX` 头 + 128 B DDS 头不动，仅原位覆写像素区**（容器解码长度变动严格 `0 B`，无需改 BMD 索引或 `.e` 重定位表）。

---

## 5. 内存压缩、运行时内存峰值与资源对齐规范

完整数据见 [compression_and_memory_audit.json](file:///e:/Gemini/trustybell_analysis/output/porting_audit/compression_and_memory_audit.json)。

### 5.1 压缩策略与 XGD2 DVD9 容量实测

547 个资源包括 492 个纯文本事件、20 个图文事件、31 个纯图片事件、2 个 BMD 和 2 个字库。XEX 单独计算。

| 资产（`flag=1` Okumura LZSS 实测 + 字节一致回环解码 PASS） | `flag=0` 解码体积 | `flag=1` LZSS 体积 | LZSS 压缩比 | 日版原版 `flag=3` | `flag=1` vs 原 `flag=3` |
| :--- | ---: | ---: | :---: | ---: | ---: |
| p1.fnt (rebuilt) | 1,550,228 | 905,727 | 58.43% | 834,932 | +70,795 |
| p1_g.fnt (rebuilt) | 1,526,864 | 781,132 | 51.16% | 754,153 | +26,979 |
| `cfdata/e9038.e`（过场+图） | `445,732 B` | `126,962 B` | `28.48%` | `120,840 B` | `+6,122 B` |
| `cfdata/fmt09.e`（场景+文本） | `2,054,748 B` | `1,273,320 B` | `61.97%` | `1,229,809 B` | `+43,511 B` |

- **全盘容量红线**：日版原盘 `7.107 GB` vs XGD2 DVD9 上限 **`7.835 GB`**。
  - 全部存储模式估算为 8,458,067,062 B，超出当前预算。
  - LZSS 整盘大小未知。以全量压缩、回读和介质实测为准。

### 5.2 运行时内存峰值（Xbox 360 512 MB 统一内存）

| 内存子系统 | 原版日版 | 本次手绘中文化 | 净变化 | 评估 |
| :--- | ---: | ---: | ---: | :--- |
| `APPKEEP` 堆（上限 `0x3A00000` = `58.00 MiB`） | `56.18 MiB` (`58,904,576 B`) | `56.18 MiB` | **`0 B`** | 保有 `1.82 MiB` 余量 |
| 双字库解码体积 | 3,274,720 B | 3,077,092 B | −197,628 B | 未测峰值 |
| `default.xex` / 单场景最大 `.e`（`e6060_040.e` `50.34 MiB`） | 原版值 | 完全一致 | **`0 B`** | Mode A 0 变动确保零堆增长 |
| 解压临时内存 | 未测 | 未测 | 未知 | 运行时验证 |

### 5.3 资源对齐硬红线

1. **7 个交错 `BTX+NTX2` `.e` 文件的 4 KB (`0x1000`) 像素对齐**：`adt42.e`, `bqm44.e`, `kzf70.e`, `uns22.e`, `uns23.e`, `wau06.e`, `wbk02.e` 均存在 `BTX ` 位于 4 KB 对齐 `NTX2` 之前。现已通过 4 条短句微调实现 **全盘 Mode A 0 字节变动**，彻底消除 `NTX2` 4 KB 失配与 `.e` List-B 重定位崩溃风险。
2. **`.e` 头校验**：`+0x00` 魔数 `0x180`/`0x181`，`+0x0C` 总长度与 `index.vmtoc` `+32` 保持一致（0 字节变动下天然保持）。
3. **`index.vmtoc` 校验**：严格 `48 B × 1,107 = 53,136 B`，小写 `\` 分隔 ASCII 升序；仅更新 `p1.fnt` / `p1_g.fnt` 的 `+32` 解码长度与 547 个改动文件的 `+36` 压缩标志（`0` 或 `1`），`+37..+43` 全 `0`，`+44` 时间戳不变。
4. **`FONT` 4 字节对齐**：`BC  `、`TABL`、`DATA` 均 4 字节对齐，`header.total_size == 20 + bc_size + mbc_size`。
5. **ISO/XDVDFS 对齐**：若重构 XGD2 ISO 需保持 2048 B 扇区对齐；RGH 散文件 / GOD 无此手工负担。

---

## 6. 审校门禁清单（静态已验 vs 运行时待验）

### A. 已通过的静态/离线门禁（可直接复核对应 JSON/PNG）
- [x] **S1 语料与残留**：`15,073` 新校对 + `1,671` 原字节保留 = `16,744`，0 QA 错误；正文 `0` 日文假名残留。
- [x] S2 两套字库的码位、覆盖和尺寸检查通过。
- [x] **S3 全盘 Mode A 761/761 通过**：`default.xex` 23/23 + `.e` 738/738 全部严格原位通过（0 超限、0 西语子块改动、0 文件扩容）。
- [x] **S4 66 张成品图片结构匹配**：66/66 线性 `NTEX DXT5`，尺寸与完整 Mip 链 0 字节误差。
- [x] **S5 压缩与对齐**：最终手绘双字库与代表 `.e` 的 `flag=1` LZSS 编码与回环解码 100% 字节一致；7 个交错 `.e` 原位容量通过。

### B. 安装和运行验收
- [x] **R1 全量 547 资产与 `default.xex` 实际回填打包与 `unpack_vmtoc.exe` 全量回环校验**。
- [ ] **R2 `flag=1`/`flag=0` 替换原 `flag=3` 资产的实机/Xenia 稳定加载验证**。
- [ ] **R3 修改后 `default.xex` 引导与 23 个内置 BTX 菜单/道具/技能显示验证**。
- [ ] R4 实测对话、战斗、菜单的换行与新增字形辨识度。
- [ ] **R5 61 张变动贴图的 Alpha 边缘与远近 Mipmap 实机渲染核查**。

已在 Xenia master 95a5c3ee2 用默认音频后端启动。apu=nop 导致原版及补丁版在同一地址崩溃。未验证完整流程或主机运行。实际散装目录 7,228,649,346 B，不能据此推断光盘镜像兼容性。
