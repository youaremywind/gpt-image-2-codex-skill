# GPT Image 2 Codex Skill

这个 skill 让 Codex 可以通过**你自己的中转站**（OpenAI 兼容接口）直接调用 `gpt-image-2` 来生成图片或编辑图片。

适合分发给用三方 API / 中转站的朋友：**默认零配置**——脚本会直接复用 Codex 自己正在用的中转站地址和 Key，朋友不用做任何额外设置；只有在想覆盖时才需要配置 `.env`。

> 适用对象：在 Codex 里通过 API Key + 中转站（OpenAI 兼容接口）使用模型的人。
> 如果你用的是 ChatGPT 登录态（官方账号授权，不配 API Key），不需要中转站，也就用不上这个 skill。

它支持：

- 生成新图片
- 编辑已有图片
- 默认复用 Codex 配置（`~/.codex/config.toml` + `auth.json`）的中转站地址和 Key
- 可选：通过本地 `.env` 文件覆盖配置
- 默认把图片保存到当前工作目录

## 安装前准备

安装前请先确认：

- 你正在使用支持 `~/.codex/skills` 目录的 Codex 环境
- 你的机器上已经安装了 `uv`
- 如果不使用 Codex 已有配置，你有一个可用的**中转站**接口地址和 API Key，并且这个 Key 可以调用生图模型（不同中转站模型名可能不同，如 `gpt-image-2` / `gpt-image-1` / `gpt-image`，以你的中转站文档为准）

## 安装步骤

1. 把这个仓库克隆到本地 Codex 的 skill 目录中，并命名为 `gpt-image-2`。

```bash
mkdir -p ~/.codex/skills
git clone <your-repo-url> ~/.codex/skills/gpt-image-2
```

2. 安装这个 skill 依赖的 Python 包：

```bash
uv sync --project ~/.codex/skills/gpt-image-2
```

### （可选）配置 `.env`

**默认情况下不需要配置任何东西。** 脚本会自动读取 Codex 自己的配置：

- `~/.codex/config.toml`：当前 `model_provider` 的 `base_url`（中转站地址）
- `~/.codex/auth.json`：API Key（按 provider 的 `env_key` 找，缺省用 `OPENAI_API_KEY`）

也就是说，只要你能在 Codex 里正常用中转站聊天，生图/修图通常也是零配置直接可用。

只有在需要覆盖时才创建 `.env`：

```bash
cp ~/.codex/skills/gpt-image-2/.env.example ~/.codex/skills/gpt-image-2/.env
```

填入你**自己的中转站**地址和 API Key：

```env
IMAGE_API_BASE_URL=https://your-relay.example.com/v1   # 换成你的中转站地址（含 /v1）
IMAGE_API_KEY=your_api_key_here                        # 换成你的 Key
IMAGE_MODEL=gpt-image-2                                # 中转站上的生图模型名，以你的中转站文档为准
IMAGE_API_TIMEOUT=420                                  # 生图较慢，建议保持较大超时
```

配置优先级（从上到下）：`.env` 文件 → 环境变量 → Codex 配置 → OpenAI 官方默认地址。

如果 Codex 没有自动刷新 skill 列表，建议新开一个对话再试。

## 验证安装

先执行下面的命令，确认脚本能正常运行：

```bash
uv run --project ~/.codex/skills/gpt-image-2 \
  python ~/.codex/skills/gpt-image-2/scripts/gpt_image_2.py --help
```

### 测试生成图片

```bash
uv run --project ~/.codex/skills/gpt-image-2 \
  python ~/.codex/skills/gpt-image-2/scripts/gpt_image_2.py \
  generate --prompt "一只戴橙色围巾的猫，儿童绘本风格" --paths-only
```

### 测试批量生成不同图片

```bash
uv run --project ~/.codex/skills/gpt-image-2 \
  python ~/.codex/skills/gpt-image-2/scripts/gpt_image_2.py \
  generate-batch \
  --prompt "一只戴橙色围巾的猫，儿童绘本风格" \
  --prompt "一只戴蓝色帽子的小狗，儿童绘本风格" \
  --output-dir ./generated --paths-only
```

也可以使用 `--prompts-file prompts.txt`，每行一个 prompt；`--workers 4` 控制并发数。

### 测试编辑图片

```bash
uv run --project ~/.codex/skills/gpt-image-2 \
  python ~/.codex/skills/gpt-image-2/scripts/gpt_image_2.py \
  edit --image /path/to/input.png --prompt "把背景改成雪山黄昏" --paths-only
```

生成图片和编辑图片在默认情况下都会传 `size=auto`；只有当你明确传了 `--size` 时，才会优先使用你指定的尺寸。

## Codex 会在什么场景下触发这个 Skill

安装完成后，Codex 在遇到下面这类请求时，应该更容易命中这个 skill：

- “帮我画一张图”
- “生成一张海报草图”
- “帮我做一张配图”
- “改这张图片”
- “换掉这张图的背景”
- “基于这张图继续修改”

## 输出文件行为

- 默认情况下，图片会保存到当前工作目录
- 默认文件名会根据 prompt 生成一个较短的可读名称，并附带微秒级时间戳
- `generate --n N` 支持同一 prompt 一次生成 N 张图
- `generate-batch` 支持多个不同 prompt 并发生成，默认最多 4 个并发请求
- 你可以用 `--output-dir` 指定输出目录
- 单个 `generate` / `edit` 可以用 `--output` 直接指定输出文件名；`generate-batch` 使用 `--output-dir` 分别保存

## 常见问题

### 1. 提示 `No API key found`

说明 Codex 配置和 `.env` 里都没找到可用的 Key。

- 确认 `~/.codex/auth.json` 里有你的中转站 Key，并且键名是 provider 的 `env_key`（缺省 `OPENAI_API_KEY`）
- 或者在 `.env` 里手动指定 `IMAGE_API_KEY`（和 `IMAGE_API_BASE_URL`）

### 2. 提示连不上 / 超时（`Could not reach the image API`）

- 确认用的中转站地址正确（含 `/v1`），它可能来自 `~/.codex/config.toml` 的 provider，或 `.env` 的 `IMAGE_API_BASE_URL`
- 确认中转站本身可用：没欠费、没限流、域名能正常访问
- 生图较慢时调大 `IMAGE_API_TIMEOUT`（如 `600`）

### 3. 提示模型不存在 / 参数不支持

- 中转站上的模型名可能不是 `gpt-image-2`，去中转站文档查可用的生图模型名，改 `IMAGE_MODEL`
- 某些中转站不支持 `background` / `input_fidelity` 等参数，去掉对应参数重试即可

### 4. 提示 `Your request was blocked`

如果响应头里包含 `server: cloudflare` 或 `cf-ray`，通常说明请求被你配置的接口地址前面的 Cloudflare 或其他边缘防护拦截了。
这种情况下一般需要去对应域名的 Cloudflare 后台放行图片接口路径。

### 5. Skill 没有在 Codex 里生效

请检查：

- 安装目录是不是 `~/.codex/skills/gpt-image-2`
- 这个目录下是否存在 `SKILL.md`
- 安装完成后是否重新开了一个新的 Codex 对话

## 目录说明

这个仓库里的关键文件如下：

- `SKILL.md`：Codex 的触发说明和使用规则（含决策树、prompt schema、use-case 分类法）
- `agents/openai.yaml`：Codex UI 展示信息
- `scripts/gpt_image_2.py`：真正执行生成图和编辑图的 Python 脚本
- `references/prompting.md`：提示词编写原则（结构、特异性、不变量、迭代）
- `references/sample-prompts.md`：各 use-case 和素材类型的可直接套用的提示词模板
- `references/image-api.md`：CLI/API 参数速查
- `.env.example`：配置模板
- `pyproject.toml`：通过 `uv` 管理的 Python 依赖

## 欢迎一起共建

如果你在使用过程中发现了问题，或者你有更好的触发词设计、参数处理方式、输出命名策略、图片编辑能力补充，欢迎一起完善这个 skill。

无论是提 Issue、发 PR，还是补充文档和使用案例，都非常欢迎。希望这个 skill 能在大家的持续迭代下变得更稳定、更好用。
