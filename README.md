# 一槌定暴富 · 游云竞拍助手

面向《崩坏3》「一槌定暴富！」活动的本地估价工具。选用游云时，输入开局播报的紫金红总件数，再逐步补充个人情报，网页会自动更新整批藏品的预估价值。

**项目来源：本项目基于 [FullError11/bbb_tool](https://github.com/FullError11/bbb_tool) 改进而来。** 感谢原作者 FullError11 提供命令行预测工具、奇珍之夜历史样本、藏品图鉴和 C++ 组合求解器。本仓库保留了[上游版本 `2541221`](https://github.com/FullError11/bbb_tool/tree/25412216018fef01ef96c15be3856b0310dfb953) 的提交历史。

![游云竞拍助手：左侧录入品质和尺寸情报，右侧显示估价、价值构成和已知占格](docs/youyun-preview.png)

## 相比原项目的改进

- **单页录入**：紫、金、红和 1×1 至 3×3 的九种尺寸同屏展示，件数与均价可以分开填写。
- **联合估价**：用 OR-Tools CP-SAT 同时校验总占格、品质、尺寸和均价。每件藏品只计价一次，已知情报优先于历史样本。
- **核对结果**：显示各品质的价值构成、剩余占格和一组可行的物品组合；情报冲突时暂停估价并提示核对。
- **对局管理**：支持撤销、保存本局、恢复历史记录和一键开始新一局。记录保存在当前浏览器中。
- **Windows 兼容**：提供双击启动脚本，并修复原组合求解器在中文目录下读取图鉴的问题。

## 快速开始（Windows x64）

1. 安装 **64 位 Python 3.13**，确保 PowerShell 可运行 `py -3.13 -V`。
2. 下载并解压本仓库，或使用 Git 克隆。双击根目录下的 **`启动网页版.cmd`**。首次启动需要联网安装 [Python 依赖](requirements-web.txt)，依赖仅安装到项目内的 `.auction-libs` 目录。
3. 浏览器会自动打开 [本地估价页面](http://127.0.0.1:18763/)。使用期间保留启动窗口，退出时关闭窗口，或点击网页右上角的「? → 停止本地服务」。

主页面的游云估价和图鉴查询无需编译 C++ 扩展。独立的「组合反推」和命令行 `--boost` 需要另行构建扩展，见下方说明。

## 如何录入情报

**未知留空，确定没有才填 0 件。** 总占格是全部藏品占用的格数之和，不是总件数。均价可以输入 `896000`、`89.6万` 或 `89.6w`。横竖方向分别计算，如 1×3 和 3×1 不合并。

例如，开局播报紫金红共 3 件，总占格为 19 格。已知以下两组尺寸情报：

| 尺寸 | 件数 | 均价 | 占格 | 总价 |
| --- | ---: | ---: | ---: | ---: |
| 3×3 | 2 | 896,000 | 18 | 1,792,000 |
| 1×1 | 1 | 35,000 | 1 | 35,000 |
| 合计 | 3 | — | 19 | **1,827,000** |

这两组已经占满 19 格。再填「红色 2 件、均价 896,000」，总价仍为 **1,827,000**，因为品质与尺寸描述的是同一批藏品。

「价值确定」表示在当前图鉴和取整规则下，所有可行组合的总价相同。其他结果是估计；保守、乐观估价是参考情景，不是保底价或统计置信区间。完整规则见[网页版使用说明](网页版使用说明.md)。

## 开发与测试

网页入口是 [webapp.py](webapp.py)，界面位于 [web/](web/)，联合求解逻辑位于 [predictor/youyun.py](predictor/youyun.py)。历史样本来自 [examples.jsonc](examples.jsonc)，物品价格与尺寸来自 [Items.json](Items.json)。原有命令行预测、组合搜索和回测用法见[命令行说明](docs/cli.md)。

在仓库根目录手动启动网页：

```powershell
py -3.13 -m pip install --target .auction-libs --only-binary=:all: -r requirements-web.txt
py -3.13 -B -X utf8 webapp.py
```

如需组合反推，请先安装 CMake 和 Visual Studio 的 C++ 桌面开发工具。在 **x64 Native Tools Command Prompt** 中进入项目根目录，执行：

```bat
cmake -S solver -B solver/build -G "NMake Makefiles" -DCMAKE_CXX_COMPILER=cl -DCMAKE_BUILD_TYPE=Release -DPython3_EXECUTABLE="%LocalAppData%\Programs\Python\Python313\python.exe"
cmake --build solver/build
```

如果 Python 安装在其他目录，请将 `Python3_EXECUTABLE` 改为 `py -3.13 -c "import sys; print(sys.executable)"` 输出的路径。构建成功后，`solver/build` 中应有 `slover*.pyd`。安装网页依赖并构建扩展后，可运行完整测试：

```powershell
py -3.13 -B -X utf8 -m unittest discover -s tests
py -3.13 -B -X utf8 -m unittest discover -s solver/tests
```

## 致谢与使用说明

原项目及其数据的使用说明见 [FullError11/bbb_tool 原版 README](https://github.com/FullError11/bbb_tool/blob/25412216018fef01ef96c15be3856b0310dfb953/README.md)。第三方组件保留各自的许可和版权声明。本工具为非官方项目，仅供手动录入和估价参考。
