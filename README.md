# SYNPhotoHelper

让群晖相册（Synology Photos）可以按照片里的文字搜索。

它定时把相册里的新照片过一遍：取每张照片的缩略图，用容器里自带的 OCR 模型读出图中的文字，再把文字追加到这张照片的「描述」里。之后在群晖相册自带的搜索框里输入照片上的字，就能找到这张照片。

*English: SYNPhotoHelper reads the text in your Synology Photos pictures with an OCR model that runs inside one container, and appends it to each photo's description through the Synology Photos web API, so the built-in search finds photos by the words in them.*

## 工作方式

- **一个容器**：一个 Python 文件 `synphotohelper.py`，用 Docker 运行，不需要别的服务。
- **读照片**：用一个 DSM 账号登录群晖相册的网页接口，下载照片的缩略图（XL 尺寸）。不用挂载照片文件夹，HEIC 等格式也能处理。
- **识别文字**：内置 [RapidOCR](https://github.com/RapidAI/RapidOCR)（PaddleOCR 模型，ONNX 运行），中文和英文效果好，不需要 API 密钥，照片不会离开你的 NAS。
- **写回相册**：通过群晖相册的接口把文字写进照片描述，放在 `[OCR] … [/OCR]` 标记之间。你原来写的描述会保留，重复运行不会重复添加。没有文字的照片不会改动。
- **记住进度**：处理过的照片记在 `./data/state.db`，重启后不会从头再来。

## 部署（群晖 Container Manager）

1. 在 DSM 里新建一个用户（例如 `photohelper`），给它 Synology Photos 的使用权限。这个账号不能开两步验证。
   - 要处理「共享空间」，这个账号需要有共享空间的管理（编辑）权限。
   - 要处理某个人「个人空间」里的照片，就用那个人的账号。
2. 把这个仓库的文件放到 NAS 上的一个文件夹，例如 `/volume1/docker/synphotohelper`。
3. 把 `.env.example` 复制为 `.env`，填好 NAS 地址、账号和密码。
4. 打开 Container Manager → 项目 → 新增，路径选这个文件夹，使用里面的 `docker-compose.yml`，然后启动。第一次启动需要下载和构建镜像，要等几分钟。
5. 在容器日志里能看到每次扫描的结果，例如 `Scan finished: 12 new with text, 30 without text …`。

想先看看效果而不改任何照片，可以在 `.env` 里设置 `DRY_RUN=true`，日志里会显示本来要写入的文字。

不用 Container Manager 的话，在这个文件夹里运行：

```bash
cp .env.example .env   # 然后编辑 .env
docker compose up -d --build
docker compose logs -f
```

## 设置（`.env`）

| 名称 | 说明 | 默认 |
| --- | --- | --- |
| `SYNO_URL` | NAS 的地址，和浏览器里打开 DSM 的一样，例如 `http://192.168.1.10:5000` | 必填 |
| `SYNO_USER` / `SYNO_PASSWORD` | 登录群晖相册的 DSM 账号 | 必填 |
| `SYNO_VERIFY_SSL` | 用 https 且是 NAS 自签名证书时设为 `false` | `true` |
| `SYNO_SPACES` | `personal`（个人空间）、`shared`（共享空间），或 `personal,shared` | `personal` |
| `SCAN_INTERVAL_MINUTES` | 多久检查一次新照片 | `60` |
| `DRY_RUN` | `true` 时只记录日志，不改照片 | `false` |
| `OCR_MIN_SCORE` | 低于这个可信度的文字行会丢掉（0 到 1） | `0.5` |
| `OCR_MAX_CHARS` | 每张照片最多写入多少个字 | `2000` |
| `MAX_RETRIES` | 出错的照片最多重试几次 | `3` |
| `OCR_REC_MODEL` / `OCR_REC_KEYS` | 换用其他 PaddleOCR 识别模型（ONNX）和字表，例如日文模型，文件放在 `./data` 里，路径写 `/data/…` | 内置中英文模型 |

## 目前的限制

- **日文**：内置模型认汉字，但平假名、片假名识别得不好。可以下载 PaddleOCR 的日文识别模型（ONNX 格式）和字表放进 `./data`，用 `OCR_REC_MODEL` / `OCR_REC_KEYS` 换上；这个替换还没有实际测试过。
- **英文**：识别结果里单词之间的空格有时会丢（例如 `invideos`），按整个单词搜索可能搜不到。
- **群晖相册接口不是官方公开文档**：用到的接口参考了其他开源项目（见下），在真实 NAS 上还需要你自己确认一次。
- 缩略图还没生成好的新照片会先跳过，下次扫描再处理。

## 测试

`tests/` 里有一个模拟的群晖相册接口和几张带文字的示例图片，测试会用真实的 OCR 模型跑完整流程：

```bash
docker build -t synphotohelper .
docker run --rm -v "$PWD:/src" -w /src synphotohelper sh -c "pip install -q pytest && python -m pytest -q tests"
```

也可以单独运行模拟接口，再让容器连上它看效果：`python tests/mock_synology.py --port 5000`，然后访问 `http://localhost:5000/_mock/photos` 查看写入的描述。

## 参考与授权

- 群晖相册接口的用法参考了 [synology-photos-ai](https://github.com/superherosteve1/synology-photos-ai)（MIT）和 [SynologyPhotosAPI](https://github.com/zeichensatz/SynologyPhotosAPI) 的非官方文档。
- `tests/photos/` 里的图片来自 [RapidOCR](https://github.com/RapidAI/RapidOCR) 的测试文件，按 Apache License 2.0 授权，见 `tests/photos/NOTICE`。
- 旧版的 Rust 和 Python 代码已从当前版本移除，需要时可以在 git 历史里找到。

MIT License
