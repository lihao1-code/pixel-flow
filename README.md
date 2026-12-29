# PixelFlow

[![Checks](https://github.com/lihao1-code/pixel-flow/actions/workflows/test.yml/badge.svg)](https://github.com/lihao1-code/pixel-flow/actions/workflows/test.yml) [![License: MIT](https://img.shields.io/badge/license-MIT-286b58)](LICENSE)

Self-hosted batch image processing with Docker Compose, FastAPI and Redis Queue.

在本机一次处理多张 JPG、PNG 和 WebP。拖入图片，选择尺寸、水印和目标体积，随后可以关闭页面，稍后从任务历史取回结果。图片留在你部署的机器上。

![PixelFlow 工作台](docs/images/studio.png)

在上传区点击 **全部添加**，可用随附的三张示例图试用 JPG、WebP 和 PNG。示例图在浏览器中生成，点击 **开始处理** 后才会上传。选好图片后可逐张移除，点击 **重置** 只恢复处理参数。

[深色模式](docs/images/dark.png) · [手机工作台](docs/images/mobile.png) · [手机队列监控](docs/images/phone-monitor.png) · [手机回放](docs/images/mobile-replay.png) · [批量参数示例](docs/images/workspace.png)

## 快速开始

准备 Python 3、Docker 和支持 `--wait` 的 Compose v2，使用 Linux 容器。首次构建需要访问 Docker Hub 和 PyPI。

```bash
git clone https://github.com/lihao1-code/pixel-flow.git
cd pixel-flow
python3 start.py
```

Windows 可使用 `py -3 start.py`。启动脚本在首次运行时生成随机数据库密码并写入本地 `.env`，随后构建镜像、启动服务并等待健康检查。打开 [本地网页](http://127.0.0.1:8088/)。

**仅供可信环境使用。** 默认只监听本机。服务没有登录和用户隔离，能访问页面的人都能查看、下载和删除历史批次。不要直接暴露到公网。已完成批次默认保留 24 小时，请及时下载。

如果端口已被占用，先运行 `python3 scripts/setup_env.py`，在生成的 `.env` 中改写 `HTTP_PORT`，再运行启动脚本。已有数据库卷时请保管好原来的 `.env`。

## 怎样选参数

| 需求 | 设置 | 结果 |
| --- | --- | --- |
| 给单张图限制体积 | 保持原始尺寸，目标 200 KB，保留格式 | 原文件已达标且无需其他处理时直接保留原字节 |
| 批量生成同长边配图 | 等比缩放，目标长边 600 px | 768×512 变为 600×400，竖图独立计算 |
| 严格输出方图 | 自定义宽高 400×400 | 直接拉伸，原比例不同时可能变形 |
| 给透明图加文字 | PNG 或 WebP，输入水印 | 保留透明通道，转 JPG 时透明区域会被填充 |

每批最多 20 张，单图最多 10 MiB 和 2400 万像素，含表单的请求最多 100 MiB。目标体积以每张输出为准，1 KB = 1000 字节。JPG 和 WebP 在有限次数内尝试质量参数，PNG 使用无损编码。只有主动允许降低分辨率时，超出目标的图片才会进一步缩小。达不到目标仍可下载实际结果。单张坏图会显示失败原因。

![处理进度与两个 Worker 的实际分工](docs/images/results.png)

同宽高比图片可以拖动滑块检查细节，也可并排查看尺寸、体积和格式。页面支持深浅色切换，英文界面仍有部分中文提示。

![原图与输出对比](docs/images/comparison.png)

## 容器如何协作

```mermaid
flowchart LR
  Browser[浏览器] -->|8088| N[Nginx]
  N -->|front| A[FastAPI]
  A -->|每张图一个任务| R[(Redis / RQ)]
  R --> W[Worker × 2]
  A <-->|批次与单图状态| P[(PostgreSQL)]
  W -->|处理记录| P
  A <-->|上传与下载| V[(images_data)]
  W <-->|读取原图与写入结果| V
```

- Nginx 是唯一发布端口的服务。API 同时连接 front 和内部 data 网络，Worker、Redis、PostgreSQL 只连接 data。数据库使用 pg_data 卷，首次初始化执行 [建表脚本](db/init.sql)。
- 两个 Worker 共用同一镜像。每个 Worker 轮流优先读取高、高、普通、高、普通、低队列，首选队列为空时继续尝试其他队列。运行中的任务不会被抢占，分工比例随任务耗时变化。
- 实时面板结合心跳和任务记录判断状态，历史分工按批次单独汇总。对部分临时文件读写错误，最多重试 3 次，依次等待 1、2、4 秒。
- Redis 队列在内存中，重启可能丢失未完成任务。命名卷可保留历史和图片，但无法替代备份。这里是单机多进程部署，不提供跨主机高可用。

## 在同一批中设置不同优先级

选图后，在文件名旁分别选择高、普通或低。标为「默认」的行跟随右侧默认优先级，单独指定过的行保持不变。「全部跟随默认」只清除单图设置。尺寸、水印、格式和压缩参数仍然整批共用。

![单图优先级](docs/images/workspace.png)

上传前可修改，提交后本批设置固定。服务先逐张校验，再将合法图片作为独立任务一起写入 Redis。高优先级获得更多领取机会，已开始的图片不会被抢占。结果列表保留上传顺序，在调度回放中查看实际开始顺序。

API 的 params 可包含 `"priority":"normal"` 和按文件顺序排列的 `"image_priorities":["low","high","normal"]`。数组长度必须与文件数一致，包含可能校验失败的文件。省略数组时整批沿用默认优先级。单图详情和 ZIP 的 manifest.json 包含每张图片的实际优先级。

本次单批实测上传 18 张图片，分别设置高 9 张、普通 6 张、低 3 张。两个 Worker 在前 12 次处理开始记录中合计取到高 6、普通 4、低 2。实际次序会受任务耗时、队列余量和 Worker 轮询位置影响。

![同一批的三种优先级回放](docs/images/single-replay.png)

[手机端逐张设置](docs/images/mobile-priorities.png)

## 回看 Worker 的处理顺序

处理完成后，在本批分工旁点击 **调度回放**。也可以在 **任务历史** 点击某一行的 **回放**，或勾选最多 10 个已结束批次，再点 **合并回放**。观察不同优先级时，请选择处理时间重叠的批次。

![两个 Worker 的处理记录与逐步回放](docs/images/replay.png)

- 播放间隔可选 0.2、0.5、1.2 或 2 秒。拖动进度条、单步前进后退或点击色块可定位图片，查看开始时间、结果与实际耗时。
- 数字表示所选批次按 PostgreSQL 记录的处理开始时间排列的序号。它不能精确还原 Redis 出队时刻。相同时间用图片 ID 排序。没有 Worker 或开始时间的记录会跳过并提示。
- 回放读取已有批次详情，不会重新处理图片或写入额外记录。只显示所选批次当时实际参与的节点，过期和删除的批次不能再回放。

## 新批次从哪一档开始？

只有三个队列都空、两个 Worker 都已结束手中的任务，才会清零两者的轮询位置。此时提交高 9 张、普通 6 张、低 3 张，两个 Worker 都会优先从高开始。队列暂时空了但还有图片在处理时，新批次沿用各自的进度。空轮询不推进位置，首选队列没有图片时会尝试其他队列。

Worker 空闲时约每 100 毫秒检查一次。正常结束时立即释放任务登记。如果进程被强制终止，登记从领取起保留最多 240 秒（任务超时 180 秒，另加 60 秒余量），这段时间内可能沿用原位置。

在独立的 Ubuntu 测试实例中，先让两个 Worker 各领取两张普通图片，下一轮首选均为普通。分别在两者都忙、仅一个忙时提交上述混合批次，两次都从普通继续。每次完全空闲后再连续测试两批，每批开始前都等上一批处理完，两个 Worker 的前六次均为「高、高、普通、高、普通、低」。复现步骤见 [自动测试](.github/workflows/test.yml) 中的 Idle reset 和 [测试脚本](scripts/idle_check.py)。

## 三个队列同时积压时会发生什么？

在 Ubuntu 上先关闭测试实例的 Worker，按低、普通、高的顺序各提交 20 张编号 PNG。确认 Redis 三个队列各有 20 个任务后，同时启动两个 Worker，转换为 WebP。按 PostgreSQL 的开始时间统计，并逐张比对 Worker 日志里的图片 ID、节点和耗时。

| 前 24 张开始处理的图片 | 高 | 普通 | 低 |
| --- | ---: | ---: | ---: |
| 旧版 2528aaf | 20 | 4 | 0 |
| 修复版 | 12 | 8 | 4 |

本次两轮各 60 张全部成功。修复后，两个 Worker 各自前三轮都按「高、高、普通、高、普通、低」领取。3∶2∶1 描述的是三个队列持续有任务时，每个 Worker 在完整六次领取中的分配。队列变空会回退到其余队列，两个 Worker 的进度也可能不同，因此任意时间窗口和最终总数没有固定比例。[查看两轮的 120 条实测记录](docs/priority-trace.csv)。

旧版改变了配置列表，RQ 3.1 实际读取的是单独保存的队列顺序。当前版本用 Redis Lua 脚本原子完成选队、领取、登记在途任务和推进对应 Worker 的轮询位置。升级 RQ 时请重新运行回归测试。

在全新的测试目录中使用空数据库和独立端口复现。以下命令适用于 Linux，运行前确认项目名和端口未被占用。测试会写入 60 张生成图片，不要在日常实例上运行。

```bash
python3 scripts/setup_env.py
export COMPOSE_PROJECT_NAME=pfprioritytest HTTP_PORT=18189 HTTP_BIND=127.0.0.1
docker compose up --build -d --wait nginx
docker compose exec -T api python -m scripts.priority_check seed
docker compose up -d --no-deps --wait worker
docker compose exec -T api python -m scripts.priority_check verify
docker compose logs worker
docker compose stop
unset COMPOSE_PROJECT_NAME HTTP_PORT HTTP_BIND
```

## 运行与验证

```bash
docker compose ps
docker compose logs --tail 30 worker
docker compose up -d --scale worker=3
docker compose up -d --scale worker=2
```

在 `.env` 设置 `RETENTION_HOURS=0` 可关闭自动清理，修改后运行 `docker compose up -d`。默认周期检查已结束批次，按最后完成时间计算保留期。手动删除也会移除该批次的图片。停止服务用 `docker compose stop`，恢复用 `docker compose start`。

开发测试建议在 Python 3.12 虚拟环境中运行。最后一条命令需要本机服务已启动，会创建并删除自己的测试批次。

```bash
python -m pip install -r requirements.lock -r requirements-dev.txt
python -m pytest -q
python scripts/generate_samples.py --count 6
python scripts/smoke.py http://127.0.0.1:8088
```

将 samples 中的编号图片拖入网页即可复现实例。自动集成检查从 Nginx 入口分别提交三种优先级的混合批次，核对坏图隔离、输出像素、实际字节数、ZIP 内容和删除结果。详见 [测试脚本](scripts/smoke.py) 和 [持续集成配置](.github/workflows/test.yml)。

## 许可

项目代码使用 [MIT](LICENSE)。中文水印字体 Noto Sans CJK SC 由其权利人按 [SIL OFL 1.1](assets/FONT_LICENSE.txt) 授权，见 [字体说明](assets/NOTICE.txt)。
