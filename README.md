# 人民币四资产组合回测

回测 55% 国开债、30% 人民币纳指 100、7.5% 黄金和 7.5% 有色金属，比较月末、季末、年末再平衡和买入后持有。另外比较 50% 人民币纳指 100 加 50% 国开债策略，每年 12 月末恢复 50/50 权重。

## 每日定投回测

五种策略和四个标的统一从 **1986 年 1 月 2 日**首个可用纳指日收盘开始，到 **2026 年 11 月 30 日**结束。每个纳指交易日按当日策略净值投入 100 元人民币，共投入 10,309 次，五种策略及单独定投纳指 100 各累计投入 1,030,900 元。纳指和美元兑人民币使用实际日度观测，国开债和商品沿用月度代理，美元资产按日折算。

### 绩效指标

| 标的或策略 | 一次投入累计收益 | 定投累计收益 | 定投期末市值（元） | 年化收益 | 年化波动 | 夏普率 | 卡玛率 | 索提诺率 | 最大回撤 |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| 月末再平衡 | 6287.24% | 1037.57% | 11,727,208.34 | 10.69% | 9.19% | 1.155 | 0.322 | 2.331 | -33.19% |
| 季末再平衡 | 6818.16% | 1112.38% | 12,498,379.53 | 10.91% | 9.19% | 1.176 | 0.349 | 2.392 | -31.28% |
| 年末再平衡 | 7308.76% | 1200.12% | 13,402,942.59 | 11.10% | 9.21% | 1.192 | 0.350 | 2.436 | -31.74% |
| 买入后持有 | 13905.96% | 2273.34% | 24,466,788.82 | 12.84% | 17.49% | 0.780 | 0.183 | 1.318 | -70.29% |
| 纳指 100 / 国开债 50/50（年末再平衡） | 12576.80% | 1897.69% | 20,594,233.62 | 12.56% | 12.91% | 0.984 | 0.252 | 1.808 | -49.88% |
| 国开债代理 | 1466.06% | — | — | 6.95% | 7.46% | 0.941 | 0.328 | 1.641 | -21.20% |
| 纳指 100（人民币） | 42640.89% | 4924.16% | 51,794,042.58 | 15.96% | 25.17% | 0.714 | 0.197 | 1.213 | -81.07% |
| 黄金代理 | 2359.51% | — | — | 8.14% | 15.82% | 0.568 | 0.211 | 1.249 | -38.61% |
| 有色金属代理 | 1738.67% | — | — | 7.38% | 20.35% | 0.447 | 0.114 | 0.771 | -64.84% |

年化收益、波动、夏普率、卡玛率、索提诺率和最大回撤按一次投入的首日及月末净值计算。年化无风险利率和交易成本均为零。

[每日定投报告](results/daily-dca/report.md) · [逐日收益与持仓 CSV](results/daily-dca/daily.csv) · [绩效汇总 CSV](results/daily-dca/performance.csv)

### 四个标的与两种年末再平衡策略

![四个标的与两种年末再平衡策略的累计收益率，虚线为每日定投](results/daily-dca/nav.png)

实线为一次投入。纳指 100 及两种年末再平衡策略的定投以同色虚线表示。纵轴以市值与投入成本的比值为对数刻度，标签显示累计收益率。

### 五种策略的一次投入与每日定投

![一次投入和每日定投累计收益率](results/daily-dca/dca.png)

## 月末历史回测（含 1985 年）

[全期回测报告](results/full-period/report.md)覆盖 **1985 年 1 月至 2026 年 11 月**，共 503 个连续月末。2026 年 11 月是当前快照覆盖的最近一个完整月末。纳指 100 和美元兑人民币使用实际观测。国开债、黄金和有色金属全期使用由实际存款基准利率和商品月均价计算的代理。 [历史输入快照](data/historical_snapshot/manifest.json) · [逐月净值及来源](results/full-period/monthly.csv) · [绩效 CSV](results/full-period/performance.csv)

全期代理口径下，债券沿用最后一次公布的五年期基准利率 4.75%，黄金和有色金属代理采用国际现货价格。按原定国内基准交接的结果目前覆盖 1985 年 1 月至 2001 年 12 月。之后的交接需要 CBA02551、CBA05201、Au99.99 和 IMCI 行情。 [交接前报告](results/historical/report.md) · [基准来源和覆盖要求](#真实行情接入)

[月末净值图](results/full-period/nav.png) · [五种策略和四个标的月末净值图](results/full-period/nav_all.png) · [回撤修复时间表](results/full-period/report.md#回撤修复)

## 复现历史回测

在项目目录运行。使用 Python 3.10 或更新版本，绘图依赖 Matplotlib。图表使用随包提供的[中文字体子集](all_weather/fonts/NOTICE.txt)。

```bash
python3 -m pip install .
mkdir -p data/raw
curl -fL 'https://fred.stlouisfed.org/graph/fredgraph.csv?id=NASDAQ100&cosd=1986-01-02&coed=2026-12-18' -o data/raw/ndx_daily.csv
python3 -m all_weather dca --snapshot data/historical_snapshot --ndx data/raw/ndx_daily.csv --end 2026-11 --output out/daily-dca
python3 -m all_weather run --snapshot data/historical_snapshot --proxy-only --end 2026-11 --output out/full-period
python3 -m unittest discover -s tests -v
```

`dca` 可用 `--amount` 设定每个交易日投入的人民币金额。纳指日线从 FRED 下载，回测会逐月核对日线文件最后一笔收盘是否与历史快照一致。[FRED 纳指 100](https://fred.stlouisfed.org/series/NASDAQ100)

`--proxy-only` 启用全期代理口径，并要求历史数据快照。普通 `run` 按原定月份接入国内基准，缺失必要序列时会报出数据缺口。`--end` 接受 `YYYY-MM` 或 `YYYY-MM-DD`，指定月中的某日取上一个月末。输出目录使用新路径，可用 `--risk-free` 指定年化无风险利率。

## 纳指 100 真实回撤核对

纳指 100 人民币月末序列已核对 1985 年 1 月至 2026 年 11 月的 503 个连续月末。全段最大回撤为 **81.07%**，前高为 2000 年 3 月末，谷底为 2002 年 9 月末，2017 年 2 月末首次收复前高。计算使用 `(832.52 × 8.2774) / (4397.84 × 8.2787) - 1`。按美元日收盘计算，互联网泡沫期间从 2000-03-27 的 4,704.73 点跌至 2002-10-07 的 804.64 点，回撤为 **82.90%**。 [实际点位与汇率样本](data/reference/ndx_dotcom_monthly.csv) · [FRED 指数](https://fred.stlouisfed.org/data/NASDAQ100) · [FRED 汇率](https://fred.stlouisfed.org/data/DEXCHUS)

独立的 `daily` 子命令用于混合日频估算。它让纳指按日变化，其他三条代理在月内保持恒定，使用参数设定的固定汇率。上面的人民币历史报告采用实际汇率和月末口径。

## 真实行情接入

[导入配置](data/historical.inputs.example.json)引用的路径相对于配置文件。把行情导出放入 `data/raw/`，或把配置中的路径改为已有的导出文件。配置中的来源说明会保存在快照和报告中。

| 键 | 输入与覆盖要求 | 来源 |
| --- | --- | --- |
| `ndx` | NDX 美元价格指数收盘，覆盖 1985 年 1 月起的每个月。1985 年已由 Nasdaq 基准点位、SEC 文件和历史收盘价补齐。之后采用 FRED 日线每月最后一个收盘价。 | [1985 年点位](data/reference/ndx_1985_month_end.csv) · [Nasdaq 指数基准](https://indexes.nasdaq.com/docs/index_versions_ndx.pdf#page=1) · [SEC 月末表](https://www.sec.gov/Archives/edgar/data/65100/000119312504148818/d424b5.htm) · [FRED 日线](https://fred.stlouisfed.org/data/NASDAQ100) |
| `fx` | DEXCHUS 日频，每美元的人民币金额，覆盖 1985 年 1 月起的每个月。 | [FRED DEXCHUS](https://fred.stlouisfed.org/series/DEXCHUS) |
| `deposit` | 五年期存款基准利率生效日和年利率小数。本项目已收录 [整理后的 CSV](data/reference/deposit.csv)。1982 至 1989 年取居民整存整取五年期，1990 年起取人民银行表 2-5 的五年期。 | [世界银行历史利率表](https://documents1.worldbank.org/curated/en/693661468771852682/pdf/multi-page.pdf#page=172) · [人民银行利率表](https://guiyang.pbc.gov.cn/guiyang/113337/114084/3540759/2018051811593716305.pdf#page=45) · [续表及停止公布五年期的说明](https://guiyang.pbc.gov.cn/guiyang/113337/114084/3540759/2018051811593716305.pdf#page=46) |
| `cba02551` | 7–10 年国开行债券财富指数，需 2002 年 1 月至 2016 年 9 月，末月用于交接。 | [中债指数查询](https://indices.chinabond.com.cn/cbweb-mn/indices/single_index_query?locale=zh_CN) |
| `cba05201` | 目标财富指数，至少覆盖 2016 年 9 月起的每个月，建议保留 2016 年前可取得的实际点位供代理对照。 | [中债指数查询](https://indices.chinabond.com.cn/cbweb-mn/indices/single_index_query?locale=zh_CN) |
| `au9999` | 上海黄金交易所 Au99.99 收盘价，人民币/克。需有 2002 年 10 月交接价及之后能取得的全部月末行情。交易所的 2002-10-31 收盘价为 83.91。 | [上金所历史查询](https://www.sge.com.cn/sjzx/quotation_daily_new) · [2002-10-31 行情](https://www.sge.com.cn/sjzx/mrhqsj/509565?top=789398439266459648) |
| `imci` | 上期所有色金属期货价格指数收盘点位，覆盖 2012 年 12 月起的每个月。 | [上期所 IMCI 行情与日交易快讯说明](https://www.shfe.com.cn/eng/insights/Frontier/Index/) |
| `gold`、`copper`、`aluminum`、`lead`、`zinc` | Pink Sheet 月均价。黄金为美元/金衡盎司，有色为美元/公吨。五条可共用一个月度工作簿，覆盖 1985 年起并延伸至对照期。 | [世界银行商品价格数据库](https://datacatalog.worldbank.org/search/dataset/0038238/commodity-prices-history-and-projections) · [月度工作簿](https://thedocs.worldbank.org/en/doc/74e8be41ceb20fa0da750cda2f6b9e4e-0050012026/world-bank-commodities-price-data-the-pink-sheet) |

适配器支持以下格式。

- `csv` 读取 UTF-8 的 `date,value`，并支持 `observation_date`。日线的 `date` 为实际交易日，按升序排列。若输入已标为日历月末，仍应通过 `observation_date` 保留实际收盘日。商品月均价没有对应的单个交易日，观测日期可留空。
- `fred` 读取 FRED 日频的 `observation_date,DEXCHUS` 或 `observation_date,NASDAQ100`，也接受旧式日期表头 `DATE`。休市空值会跳过。
- `nasdaq` 读取 `Trade Date,Index Value`，日期格式为 `MM/DD/YYYY`，支持整体升序或降序。其它 Nasdaq 导出格式可转换为 `csv`。
- `pink-sheet-xlsx` 读取世界银行月度工作簿的 `Monthly Prices` 表。若使用 CSV，`pink-sheet` 格式使用 `Month,Gold,Copper,Aluminum,Lead,Zinc`，例如 `1985M01`。两种输入均采用美元名义月均价。

```bash
python3 -m all_weather snapshot --config data/historical.inputs.example.json --output out/history-snapshot
python3 -m all_weather run --snapshot out/history-snapshot --output out/history
```

快照保留规范化后的原始日期和数据，清单记录来源、原始文件校验和与快照校验和。载入时校验哈希、顺序、重复日期、月份及有效点位。核心市场序列出现缺月时会给出系列名和月份。若某条基准只覆盖到较早的月份，报告会列出实际起止日期和验证样本数。

## 计算口径

- **国开债**按等权配置四只面值为 1 的 7、8、9、10 年期等息债。上月末以当时的五年期基准利率作为票息和到期收益率，在平价上建仓。本月末按当期基准利率折现每笔尚余现金流，折现期限减去一个月。四只债券的平均全价增长作为当月收益，随后再次滚动到目标期限。月末取当时生效的存款利率，使用同一条利率定价所有期限，期限利差设为零。人民银行自 2014 年 11 月起停止公布五年期，之后的独立代理沿用 2012 年 7 月的 4.75% 基准。早期组合回撤和修复时间对这套代理假设敏感。 [人民银行五年期利率表](https://guiyang.pbc.gov.cn/guiyang/113337/114084/3540759/2018051811593716305.pdf#page=46)
- **黄金**以国际月均价乘以同期最后可用的美元兑人民币汇率，再除以 31.1034768。Au99.99 中间缺月时，使用最后实际收盘价乘以缺月代理价与该收盘月代理价的比。实际行情恢复后直接使用当月观测。
- **有色金属**先对四种美元现货的单月价格变动按 66.30%、13.06%、5.00%、15.64% 加权，再乘以月度汇率变化的增长因子。代理使用固定权重，缺少期货换月损益和逐期持仓变化。
- **交接月份**用当月真实值除以旧序列的当月值，缩放历史旧段。交接月的收益因此取自旧段，而交接后的收益来自新基准。国开债的两次缩放连乘以保持 2016 年交接连续，`handoffs.csv` 记录每次单独缩放的局部因子。历史回测截止早于交接月时，组合仅使用截止前的可用点位。
- **绩效与回撤**用连续月收益计算年化波动和夏普，标准差采用样本标准差。夏普为月均超额收益除以月收益标准差乘以 √12，年化无风险收益先换算为等效月收益。年化收益采用复利增长率。卡玛率为年化收益除以最大回撤的绝对值；索提诺率以月均超额收益除以月度下行波动（负向偏离的均方根）再换算为年化。同一水下期内首次回到前高即算修复，未修复事件保留截至样本末的前高和谷底两套时长。
- **代理验证**使用独立代理和实际点位，均从第一个共同观测月归一为 100。累计收益与最大回撤用共同观测月，月收益相关性与跟踪误差用相邻且都有配对数据的月份。跟踪误差为月收益差的样本标准差乘以 √12。常数收益的相关性和样本不足的统计量留空。

`monthly.csv` 的 `*_source`、`*_observation_date`、`*_anchor_date` 和 `*_is_gap_fill` 分别记录使用的序列、实际行情日期、缩放或填补锚点和黄金补值。独立代理、原始输入及其观测日期、月末持仓权重、收益和调仓标记均一同导出。各期月末权重从下一月生效。

## Git 历史

在项目目录使用标准 Git 命令。本地 `main` 跟踪 GitHub 的 `origin/main`。

```bash
git status --short --branch
git log --oneline
```

暂存要提交的文件后，运行 `git commit` 和 `git push`。
