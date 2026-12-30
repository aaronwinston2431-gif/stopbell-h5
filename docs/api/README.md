# 风铃到站 · H5 联调接口

本目录提供 H5 开发所依赖的本地替身。业务逻辑使用 Python 标准库，FastAPI 适配器和标准库预览入口共用同一份路由描述、数据模型、错误响应及静态资源规则。各自启动时分别持有独立内存。请让 H5 与本次会话始终访问同一个进程。

[OpenAPI 3.1 文件](openapi.json) · [政策卡演示原文](policy-manual.md) · [验证记录](validation.md)

## 本地启动

在项目根目录运行。CPython 3.12 可直接启动标准库演示。

```text
python -B -S -m server.local --port 8765
```

已按主项目说明准备 FastAPI 与 Uvicorn 的解释器可用下列命令。单进程保存会话，不要启用热重载或多 worker。

```text
python -B -m uvicorn server.app:app --host 127.0.0.1 --port 8765 --workers 1 --no-access-log
```

两个入口择一。H5 位于 [本机首页](http://127.0.0.1:8765/)，接口文档位于 [本机 OpenAPI](http://127.0.0.1:8765/openapi.json)。静态文件只读取同级 `web/`，启动前需已有前端构建结果。公开文档由 Python 定义直接生成，不依赖静态副本。未启用外部在线文档脚本。

标准库入口默认绑定 127.0.0.1。仅在预备的 Linux 容器中显式添加 `--container` 后，容器内部才可监听所有容器接口。宿主端口映射必须限定到 127.0.0.1。服务本身不启动浏览器、不访问外部站点、地图或模型，不记录访问日志。只用于本机演示，勿对外开放。

## 调用契约

基址为 `/api/v1/agent/sessions`。所有业务响应均为 JSON。下表路径相对于该基址。创建返回的 `session_id` 只定位会话。其他操作还须携带 `Authorization: Bearer <session_token>`。员工身份、真实保险箱、Webhook、外部模型、持久化库及真实面试流程不在这个求职者端联调范围内。

| 操作 | 请求 | 成功结果 |
| --- | --- | --- |
| POST 基址 | source_channel、consent、consent_version、consent_at | session_id、session_token |
| GET /{id} | 无正文 | 当前完整快照 |
| POST /{id}/messages | text | 含下一项提示或政策卡的快照 |
| PATCH /{id}/candidate | field、value | 更正已填项目后的快照 |
| POST /{id}/booking | station_id、slot_start | 预约或改约后的快照 |
| DELETE /{id}/booking | 无正文 | booking 为 null 的快照 |
| GET /{id}/export | 无正文 | candidate、booking、consent_version、consent_at |
| DELETE /{id} | 无正文 | deleted 为 true |

有正文时使用 `application/json`，UTF-8 编码，不超过 4,096 字节。只接受定义的字段，不接受重复 JSON 键或非标准浮点字面值。标准库入口使用已知 Content-Length 的普通短请求。错误体严格只有 `code`、`message` 两个键。客户端用代码区分错误，不能依赖中文文案。

| HTTP 状态 | 常见代码 | 处理 |
| --- | --- | --- |
| 400、413、415 | INVALID_JSON、BODY_TOO_LARGE、JSON_REQUIRED | 按短 JSON 重新提交 |
| 401、403 | TOKEN_REQUIRED、SESSION_MISMATCH | 缺失令牌或使用了其他会话的令牌 |
| 404、405 | SESSION_GONE、NOT_FOUND、METHOD_NOT_ALLOWED | 会话结束时回到告知页。其余情况核对请求地址与方法 |
| 409 | RETRY_CONFLICT、SLOT_TAKEN、NOT_READY、END_MINOR、HANDOFF | 读取现有状态再决定下一步，冲突的改约不会覆盖旧预约 |
| 422 | CONSENT_REQUIRED、CONSENT_VERSION、CONSENT_TIME、INVALID_CHANNEL、INVALID_INPUT、DEMO_ONLY、INVALID_SLOT | 纠正输入。拒绝真实资料与演示选项之外的答案 |
| 500、503 | INTERNAL_ERROR、DEMO_FULL | 结束不用的演示会话，必要时重新启动 |

## 同意、会话与重试

以 `poster_demo` 等演示码作为渠道，只用 1 至 48 个 ASCII 字母、数字、点、下划线和连字符，至少一个字母，不含连续七位数字。请勿放入姓名、电话或其他联系信息。勾选后发送布尔值 true、版本 `demo-1` 和当前带时区的 ISO 8601 时间。时间需包含日期、时分秒和 Z 或数值时区，支持最多六位小数。不接受未来超过五分钟或已过保存期的时间。保留传入的原字符串供回查。其余时钟取服务端实际 UTC。

本地演示的保留上限按同意时间加 30 天计算。到期后下一个业务请求先移除到期会话及预约。撤回操作立即移除该会话、令牌、已答项、预约及结果缓存。没有后台定时任务，停止进程也会清空全部数据。最多同时保留 128 个会话。

每次新的写操作建议生成独立、高熵的 `Idempotency-Key`，网络不确定时以相同键、相同载荷和相同操作重试。建议使用随机 UUID。创建时的键视同敏感凭据保管，不要输出到控制台、URL 或日志。未提供键时只能依赖具体操作的自然幂等性。

- 创建请求保存键摘要和请求指纹。相同键与内容可恢复同一个会话，变化的内容返回 409。删除后仅保留最近 2,048 个已失效创建键的不可逆摘要，拦截延迟重试。覆盖或重启后原会话及资料仍不可恢复。
- 会话内每个成功写操作最多保留最近 32 份独立回执。读取操作不缓存。重复键和相同操作返回首次快照，不会重复推进。若其间还有更新，再 GET 读取最新状态。超过窗口的请求请先核对当前进度。删除已经生效后重试会返回 404。
- 短暂断网时服务无须重建，恢复后凭原有令牌 GET 即可。令牌仅代表本地演示会话。这里没有账号体系、保险箱解密或长期存储。

## 选项与工作流

`progress.fields` 为已填写的英文键数组，`answers` 为这些键指向原始快捷答案的字典。两者保持采集顺序。`progress.done` 按已填键计数。允许的值与首选顺序如下。

| 键 | 允许的快捷项 | candidate 的值 |
| --- | --- | --- |
| birth_ym | 1998-06、2002-09、2012-03 | 所选年月 |
| area_text | 晴湾街道、沐光街道、澄溪街道 | 所选街道 |
| job_type | 全职、兼职、暂未确定 | fulltime、parttime、undecided |
| has_ebike | 有车、没车、还没想好 | true、false、null，最后一种也算已答 |
| start_text | 明天、一周内、下月 | 所选中文 |
| experience_text | 第一次、半年以内、半年以上 | 所选中文 |
| health_cert | 已持有、办理中、暂无、不确定 | holding、processing、none、unknown |

未填意向默认 undecided，健康证默认 unknown，其余未答项以 null 表示。姓名、电话只有无真实值对应的演示标记。全部数据为合成输入。消息只消费当前选项、预设短政策提问或控制命令。程序不保存自由文本聊天历史，也不处理简历、真实身份或联系方式。

- `政策`、`装备`、`薪资`、`保险`、`押金` 及相应短问句触发 [演示手册](policy-manual.md) 中的一张卡。仅该次快照的 policy 含 title、body、source、disclaimer，不改变回答进度和预约。
- `转人工` 进入 handoff 演示，`继续报名` 恢复原进度及预约。没有真实接线人。
- 预设的 `2012-03` 是合成流程终止样例，返回 end_minor，停止继续收集或预约。若由更正触发，还会移除多余答案、旧回执和预约。仍可查看、下载或删除。没有年龄推断、录用、拒录或自动筛选。
- 七项收齐后动作是 show_stations。预约成功后是 booking_confirmed。预约每站每时段仅一个演示占位，在同一锁中完成检查和变更。重复预约相同时段保留原预约 ID，取消或删除会释放占位。
- 晴湾东站、沐光广场站、澄溪路站为虚构地点。距离、在招名额、图示坐标和不可拨号码都是演示值。open_quota 表示合成在招人数，独立于预约占位数。slots 每日根据 UTC+08:00 的翌日生成三条，再扣除其他会话已选时段。请直接回传原时间串。跨日需刷新可选时段。坐标不用于真实导航。

## 技术资料

本项目以 [OpenAPI 3.1 规范](https://spec.openapis.org/oas/v3.1.0.html) 描述 JSON、路径和会话令牌。适配器设计参阅 [FastAPI 自定义 OpenAPI](https://fastapi.tiangolo.com/how-to/extending-openapi/)、[错误处理](https://fastapi.tiangolo.com/tutorial/handling-errors/) 和 [CPython 3.12 本地 HTTP 服务](https://docs.python.org/3.12/library/http.server.html)。这些链接仅为文档参考，运行时不读取它们。
