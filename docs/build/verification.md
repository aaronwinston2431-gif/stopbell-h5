# 构建核验记录

日期为 2026-12-30。实际测试环境为 Windows x64，系统 CPython 3.12.10，pip 25.0.1。测试使用工程外的独立虚拟环境。容器目标锁为 CPython 3.12.16，两者补丁版本不同。下面的 .venv 代表本地已按 [构建说明](README.md) 建立的虚拟环境。

## 可重复检查

从工程根目录执行。以下检查只用本地源码、合成接口和临时回环端口，不打开浏览器，不会联系外部服务。

| 命令 | 输入、预期与本次结果 |
| --- | --- |
| python -I -B -S checks/build/verify.py | 校验 4 份前端文件、14 项锁与 16 个包摘要、镜像引用、两个目标及端口。退出 0，列出待确认的 PSF-2.0 |
| python -I -B -S checks/build/test_controls.py | 内存中模拟修改一个 JS 字节、移除一份许可证、降级版本、改写许可标签、扩大宿主端口范围。5 项均正确拒绝，测试进程退出 0 |
| python -I -B -S checks/build/smoke.py | 禁用 site 启动标准库服务。文档含非空 paths，4 项静态资源状态、类型和内容正确，2 项脚本返回 gzip 可逐字节还原。退出 0 |
| .venv/Scripts/python.exe -I -B checks/build/verify.py --installed | 本机已安装的 14 份版本、声明及许可证文件与锁一致。退出 0 |
| .venv/Scripts/python.exe -I -B checks/build/smoke.py --fastapi | 依次启用标准库和真实 Uvicorn 服务。两套接口各通过 7 次 GET，OpenAPI 完整结构一致，退出 0 |
| python -I -B -S checks/build/verify.py --strict-fastapi | 严格应用许可检查按预期报告 typing-extensions 4.16.0 并退出 2，此命令专门验证阻断条件 |

React、ReactDOM 原文件分别为 10,751 和 131,835 字节。两份脚本在两个本地入口下的 gzip 响应体合计均为 47,655 字节。此值仅描述两份脚本，未测量网络延迟、其余页面资源或首次可用时间。

## 上游原件与安装

1. 先读取 [PyPI](https://pypi.org/) 分版本 JSON 元数据。按 [固定清单](artifacts.json) 中的文件名取得 files.pythonhosted.org 的预构建 wheel，逐个检查大小、SHA-256、ZIP 完整性、发行名、版本、运行依赖、许可表达式和许可证文件。使用 pip 的 [哈希校验和二进制限定](https://pip.pypa.io/en/stable/topics/secure-installs/) 从本地缓存离线安装。未采用源码安装或第三方镜像。pip check 报告 No broken requirements found。
2. 读取 registry.npmjs.org 中 React 和 ReactDOM 的 18.3.1 元数据，先核对 tarball 整包 SHA-512，再读取包内 package.json。每包仅取生产 UMD 与 LICENSE 两个常规文件，均保留原始字节。没有 npm 安装、生命周期脚本或 node_modules。清单按实际交付的 UMD 分发包记录，未将上游 CommonJS 依赖作为独立浏览器请求。
3. 13 个通用 wheel 加 3 个平台专用的 pydantic-core wheel 共 16 个。额外以 pip 的 --dry-run、--ignore-installed、--no-index、--only-binary=:all:、--implementation cp、--python-version 3.12、--abi cp312 及本地 wheel 缓存，分别指定 manylinux2014_x86_64 和 manylinux2014_aarch64。两次均匹配锁中 14 项。这里只检查跨平台包选择，未在 Linux 运行二进制模块。

缓存不随源代码交付。若已按清单另行备齐 16 个原始 wheel 和两个原始 npm 包，可从工程根复核全部原件。将路径改为本地缓存目录，文件保持原发布文件名。

    python -I -B -S checks/build/verify.py --wheels ../wheel-cache --npm ../npm-cache

该命令只读现有归档，不触发下载和安装。交付准备期间已用完整缓存复查，结果一致。普通完整性检查只对比随附的固定清单，清单与代码同源，不能替代上游原件核对。

## 容器验证边界

已查询 Docker 官方标签的多架构索引和两个 Linux 目标清单摘要，固定基础镜像引用。已静态检查构建目标、用户、宿主回环绑定、入口参数及健康命令的 Python 语法。未拉取镜像、执行 Docker Compose、验证 Linux 容器权限或测试 WSL。若在有 Docker 的目标环境验收，可运行下列命令。

    docker compose config
    docker compose up --build --wait
    docker compose ps
    docker compose down

预期唯一服务 stopbell 进入 healthy，宿主仅监听 127.0.0.1:8765。此处为容器验收步骤，不属于上述本地实测记录。

