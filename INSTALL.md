# DataEase Skills（WorkBuddy）安装说明

适用版本：**DataEase 2.10.21+（推荐 2.10.26）**  
技能能力：查询已有仪表板/大屏业务数据、列出资源、导出截图、创建图表等。

---

## 1. 环境准备

| 组件 | 说明 |
|------|------|
| WorkBuddy | 已安装并登录 |
| DataEase | 2.10.26（或 ≥2.10.21） |
| Python 3 | 命令行可执行 `python` / `python3` |
| OpenSSL | Windows 需安装并把 `bin` 加入 PATH（如 `C:\Program Files\OpenSSL-Win64\bin`） |
| Node.js | 仅「截图/PDF」需要；纯问数可不装 |

在 DataEase 管理后台创建 **API Key（Access Key / Secret Key）**。

---

## 2. 安装到 WorkBuddy

### Windows

1. 解压本压缩包，得到 `dataease` 文件夹（内含 `SKILL.md`、`scripts` 等）。
2. 将整个 `dataease` 文件夹复制到：

```text
%USERPROFILE%\.workbuddy\skills\dataease
```

3. 配置凭据：

```bat
cd %USERPROFILE%\.workbuddy\skills\dataease
copy .env.example .env
notepad .env
```

填写：

```bash
DATAEASE_BASE_URL=https://你的DataEase地址
DATAEASE_ACCESS_KEY=你的AccessKey
DATAEASE_SECRET_KEY=你的SecretKey
# 可选：账号密码（有 AK/SK 时优先使用 AK/SK）
# DATAEASE_USERNAME=admin
# DATAEASE_PASSWORD=******
DATAEASE_LOGIN_ORIGIN=0
```

4. （可选）截图依赖：

```bat
cd %USERPROFILE%\.workbuddy\skills\dataease
npm install
npx playwright install chromium
```

5. **完全退出并重启 WorkBuddy**（含托盘图标）。

### macOS / Linux

```bash
unzip DataEase-skills-*.zip
mkdir -p ~/.workbuddy/skills
cp -R dataease ~/.workbuddy/skills/dataease
cd ~/.workbuddy/skills/dataease
cp .env.example .env
# 编辑 .env 填入 BASE_URL 与 AK/SK
```

---

## 3. 安装后自检

在技能目录执行：

```bat
python scripts\inspect_data.py --list-datasets
python scripts\capture_dashboard.py list-resources --busi-type dashboard --limit 10
```

能返回 JSON 列表即表示连通成功。

问数示例：

```bat
python scripts\query_data.py list-views --resource-name "你的看板名称"
python scripts\query_data.py query-data --resource-name "你的看板名称"
```

业务数据在返回的 `charts[].rows` 中。

---

## 4. 在 WorkBuddy 中使用

对话中可说：

```text
@dataease 列出仪表板，并查询「销售总览」看板里各产品销售额
```

或：

```text
@dataease 打开看板「XXX」，告诉我明细表数据
```

推荐流程：找看板 → 列图表 → 拉数回答。

---

## 5. 功能说明

**已支持**

- 查询已有仪表板 / 大屏中的图表业务数据（指标、明细等）
- 列出组织、看板、图表
- 导出截图 / PDF（需安装 Playwright）
- 创建常见图表看板

**当前限制**

- 与页面上「查询组件 / 联动 / 下钻」完全同一过滤条件的结果暂不保证
- 部分复杂图型（如部分地图）的结构化输出可能不完整

---

## 6. 常见问题

1. **提示找不到 openssl**  
   Windows 安装 OpenSSL 后，把 `...\OpenSSL-Win64\bin` 加入用户 PATH，**新开**命令行窗口再试。

2. **WorkBuddy 找不到技能**  
   确认路径为 `~\.workbuddy\skills\dataease\SKILL.md`，并重启 WorkBuddy。

3. **鉴权失败**  
   检查 `DATAEASE_BASE_URL` 是否可访问，AK/SK 是否正确；优先配置 AK/SK。

4. **能列看板但拉不出数**  
   先用 `list-views` 确认图表标题，再用 `--view-title` 或 `--view-id` 精确查询。

---

## 7. 目录结构（解压后）

```text
dataease/
├── SKILL.md                 # WorkBuddy 技能说明（必填）
├── README.md
├── INSTALL.md               # 本文件
├── .env.example
├── package.json
├── agents/
├── references/
├── scripts/
│   ├── query_data.py        # 看板问数
│   ├── capture_dashboard.py
│   ├── inspect_data.py
│   ├── deploy.py
│   └── ...
└── templates/
```

如需协助部署，请联系 DataEase 技术支持并提供 DataEase 版本号与报错原文。
