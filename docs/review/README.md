# 风铃到站 ｜ 可复跑验收记录

2026 年 12 月 30 日 · Windows · Python 3.12.10 · Node 24.24.0 · Playwright 1.62.1 · Edge 159.0.4402.78

在本项目独立的 Python 环境中，用 `python -B check.py --fastapi --perf` 启动完整验证。结果码 0。运行时已配置 Node 与 Edge 的本机路径，记录未保存机器绝对路径、下载副本或凭据。仓库内报告及截图均来自同一次扩展验收。

[命令输出](run.txt) · [交互明细](e2e/report.json) · [首屏明细](cold.json) · [浏览器用例说明](../../tests/e2e/README.md) · [服务验证说明](../api/validation.md)

| 证据 | 输入和预期 | 实测 |
| --- | --- | --- |
| 服务适配器 | 标准库、FastAPI ASGI、Uvicorn 回环，核对字段、错误、授权、合并重试、时段冲突 | 33 项通过，含标准库 22 项 |
| 构建保护 | 组件改动、许可遗漏、锁定版本变化、扩大监听等反例必须被发现 | 5 项通过。另有独立许可例外说明 |
| 页面全流程 | 六种尺寸和字号组合，加拒绝、未成年、人工咨询和离线刷新 | 10/10，226 次页面检查，8,855 个交互采样点 |
| 异常交互 | 拦截任意输入，丢弃已提交的回复后重试，连续四次政策中断，本地语音模拟，跨标签撤回 | 4 组通过，未调用麦克风 |
| 普通断网 | 3/7 时断网至少十秒，恢复同会话后继续 | 10.063 秒，恢复成功 |
| 断网刷新 | 已安装 r001-03 静态缓存，断网期间重载，隐去进度直至联网 | 10.064 秒，恢复成功 |
| 冷启动 | 375、390、414 各三次新上下文。模拟延迟 125 ms，下行 4 Mbps，上行 1 Mbps，CPU 速度降至四分之一 | 9/9 低于 2 秒，中位 904 ms，最慢 1106 ms |

冷启动从导航开始计时，要求标识和同意框进入页面、插图解码、再经过两帧。另检查开始按钮在视口中且未授权时禁用。测量使用 Chromium DevTools Protocol 的网络与 CPU 模拟参数，不等同真实运营商链路或手机实测。语音成功路径为明确受控的模拟识别，失败回退单独验证。

## 尺寸与字号

每个单元格打开原始 PNG，截图无后期修图。页面可纵向滚动，控件检查逐一滚入可见区后取样。首屏示例和针对按钮的截图分别保留。

| 视口 | 根字号 | 首页 | 同意后 | 进度 | 站点 | 结果 |
| --- | --- | --- | --- | --- | --- | --- |
| 375 × 812 | 16 px | [入口](e2e/full-375-100-consent.png) | [按钮](e2e/full-375-100-consent-enabled.png) | [3/7](e2e/full-375-100-progress-3.png) | [时段](e2e/full-375-100-slot-0.png) | [预约](e2e/full-375-100-booked.png) |
| 375 × 812 | 24 px | [入口](e2e/full-375-150-consent.png) | [按钮](e2e/full-375-150-consent-enabled.png) | [3/7](e2e/full-375-150-progress-3.png) | [时段](e2e/full-375-150-slot-0.png) | [预约](e2e/full-375-150-booked.png) |
| 390 × 844 | 16 px | [入口](e2e/full-390-100-consent.png) | [按钮](e2e/full-390-100-consent-enabled.png) | [3/7](e2e/full-390-100-progress-3.png) | [时段](e2e/full-390-100-slot-0.png) | [预约](e2e/full-390-100-booked.png) |
| 390 × 844 | 24 px | [入口](e2e/full-390-150-consent.png) | [按钮](e2e/full-390-150-consent-enabled.png) | [3/7](e2e/full-390-150-progress-3.png) | [时段](e2e/full-390-150-slot-0.png) | [预约](e2e/full-390-150-booked.png) |
| 414 × 896 | 16 px | [入口](e2e/full-414-100-consent.png) | [按钮](e2e/full-414-100-consent-enabled.png) | [3/7](e2e/full-414-100-progress-3.png) | [时段](e2e/full-414-100-slot-0.png) | [预约](e2e/full-414-100-booked.png) |
| 414 × 896 | 24 px | [入口](e2e/full-414-150-consent.png) | [按钮](e2e/full-414-150-consent-enabled.png) | [3/7](e2e/full-414-150-progress-3.png) | [时段](e2e/full-414-150-slot-0.png) | [预约](e2e/full-414-150-booked.png) |

## 补充场景

[政策出处](e2e/handoff-390-150-policy-during-question-2.png) · [拒绝后的咨询](e2e/decline-390-150-phone.png) · [人工接续](e2e/handoff-390-150-handoff.png) · [未成年示例](e2e/minor-390-150-minor.png) · [离线重载](e2e/offline-shell-390-150-anonymous-shell.png) · [恢复](e2e/offline-shell-390-150-restored.png) · [改约](e2e/full-390-150-rescheduled.png) · [更正](e2e/full-390-150-corrected.png) · [撤回](e2e/full-390-150-withdrawn.png)

[完整截图目录](e2e)保留 176 张原始截图。浏览器下载面板是 Edge 内置界面，下载验证还会核对文件中的七项、授权时间、当前候选记录及取消后的预约状态。下载内容不随验收材料外发。

## 范围

两套接口都通过回环契约检查，端到端浏览器用例由标准库服务提供。未实跑 Docker，未测实体手机、真实地图、真实拨号及外部服务。可选 FastAPI 链中 PSF-2.0 的适用性需另行确认，测试成功不会解除许可限制。
