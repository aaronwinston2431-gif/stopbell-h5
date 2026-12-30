# 风铃到站 · 构建与来源核对

所有命令在包含 compose.yaml 的工程根目录运行。演示仅使用合成数据。以下两个入口共享 H5 静态文件、模拟数据逻辑和 OpenAPI 文档。请一次只启动一个实例，停止后内存状态会消失。

## 默认演示

本机有 CPython 3.12 即可启动。无需安装 Python 应用包、Node、npm 或数据库。

    python -B -S -m server.local --port 8765

使用 Docker Compose V2 时，在已配置 Docker 的机器上运行

    docker compose up

打开 [演示首页](http://127.0.0.1:8765/) 或 [OpenAPI 文档](http://127.0.0.1:8765/openapi.json)。修改源码后执行 docker compose up --build。停止并移除演示容器用 docker compose down。初次构建需要从 Docker 官方仓库取得基础镜像，已有相同摘要的本机缓存可复用。

Compose 默认构建 demo 阶段。进程以非特权用户读取 server/ 和 web/，根文件系统只读。容器内通过 --container 监听 8765，宿主发布限定 127.0.0.1。每次健康检查仅向容器内的 /openapi.json 发 GET 请求，要求状态 200 且 paths 非空。宿主直接启动请省略 --container。

## 集成前确认

**FastAPI 方案有一项应用依赖超出列举的许可范围。** [FastAPI 0.170.4 元数据](https://pypi.org/pypi/fastapi/0.170.4/json) 要求 typing-extensions 至少 4.13.0，[Pydantic 2.14.4](https://pypi.org/pypi/pydantic/2.14.4/json) 要求至少 4.16.0。锁定的 [typing-extensions 4.16.0](https://pypi.org/project/typing-extensions/4.16.0/) 在公开元数据和 wheel 中均标明 PSF-2.0。Python 3.12 下还有 AnyIO、OpenTelemetry API、pydantic-core、Starlette、typing-inspection 直接引用它。删除这一项会破坏依赖闭包。

如采用 FastAPI，请先书面确认允许这个明确的 PSF-2.0 例外。默认演示以 -S 启动标准库模拟接口，应用层仅附前端 MIT 组件。它可用于 H5 联调，不能单独证明正式 FastAPI 集成已验收。

还需确认许可清单适用于应用依赖还是覆盖解释器、基础镜像和工具链。[CPython 自身许可](https://docs.python.org/3.12/license.html) 与操作系统组件需分别评估。本记录按发布包声明核对，未逐项审计容器系统层、工具链或编译扩展内部的全部链接库。没有依据承诺整个运行环境只含四种许可。

## 可选 FastAPI 入口

明确适用范围后，先停止默认演示。在 Docker Compose V2 中指定单独项目名和构建覆盖文件，避免两套入口复用同一镜像名。

    docker compose -p stopbell-api -f compose.yaml -f docs/build/fastapi.compose.yaml up --build
    docker compose -p stopbell-api -f compose.yaml -f docs/build/fastapi.compose.yaml down

本机 Windows 路径示例要求 CPython 3.12 x64 和自带 pip 支持 --python。以下安装只写项目的独立环境，不需激活，不改全局包。首次安装需要官方 PyPI 可达。

    python -I -B -m venv --without-pip .venv
    python -I -B -m pip --isolated --disable-pip-version-check --python .venv/Scripts/python.exe install --only-binary=:all: --require-hashes --no-cache-dir --no-compile --index-url https://pypi.org/simple -r requirements.txt
    python -I -B -m pip --isolated --disable-pip-version-check --python .venv/Scripts/python.exe check
    .venv/Scripts/python.exe -B -m uvicorn server.app:app --host 127.0.0.1 --port 8765 --workers 1 --no-access-log --no-proxy-headers --no-server-header

每实例只用一个 worker，以保持模拟内存数据一致。Linux 本机虚拟环境路径改为 .venv/bin/python。锁文件覆盖 CPython 3.12 的 Windows x64、Linux glibc x64 与 ARM64。没有源代码构建回退。镜像可选阶段使用 --target /opt/stopbell-packages，未启用额外功能包、遥测 SDK 或导出器。

## 离线自检

    python -I -B -S checks/build/verify.py
    python -I -B -S checks/build/smoke.py

第一个命令检查本地 UMD 和许可证的原始字节、锁文件、容器入口及端口设置，打印待确认的 PSF-2.0 条目。第二个命令仅在新建的临时回环端口核对 OpenAPI、静态文件和 gzip，测试结束后关闭。可选环境已安装时额外运行

    .venv/Scripts/python.exe -I -B checks/build/verify.py --installed
    .venv/Scripts/python.exe -I -B checks/build/smoke.py --fastapi

若验收严格限定四种应用许可，运行以下命令。当前锁的预期退出码为 2，表示可选 FastAPI 方案须另行确认。

    python -I -B -S checks/build/verify.py --strict-fastapi

[实测记录](verification.md) 列出已验证范围、复核原件的方法和未运行的环境。

## 包与来源

- [清单](artifacts.json) 给出 14 个 Python 发行包的版本、许可、运行依赖、官方元数据、16 个 wheel 文件名及 SHA-256，另含两份 npm 原包的 SHA-512 和提取文件摘要。共 8 个 MIT、4 个 BSD-3-Clause、1 个 Apache-2.0 和 1 个 PSF-2.0 Python 包。
- [React](https://registry.npmjs.org/react/18.3.1) 与 [ReactDOM](https://registry.npmjs.org/react-dom/18.3.1) 均为 18.3.1。使用官方生产 UMD，按 React、ReactDOM 顺序从 web/vendor/ 加载。未运行 npm 安装或构建命令。原始 MIT 文本在 [React 许可](../../web/vendor/react.LICENSE.txt) 和 [ReactDOM 许可](../../web/vendor/react-dom.LICENSE.txt)。ReactDOM 内嵌的 Modernizr MIT 注释保留原样。请保持 vendor 原始字节，避免换行转换。
- [官方 Python 镜像元数据](https://hub.docker.com/v2/repositories/library/python/tags/3.12.16-slim-bookworm) 的多架构索引摘要与 [本地固定记录](base-image.json) 对齐。Dockerfile 使用完整索引摘要。[Compose 构建目标](https://docs.docker.com/reference/compose-file/build/#target) 决定默认演示与可选入口。镜像和本地依赖缓存都不随源码分发。

