# 旅迹 · AdventureLog 中国定制版（服务端）

> **简体中文** · [English README ↓](#english-readme)

「旅迹」服务端基于开源旅行记录项目 [AdventureLog](https://github.com/seanmorley15/AdventureLog)（上游 v0.14.0）深度定制，在完整保留上游地点、行程、地图、协作与世界旅行能力的基础上，新增面向国内出行的 `china_ext` 扩展模块。

## 🇨🇳 `china_ext` 扩展能力

- **全国 34 省级行政区空间点亮**：内置 34 个省级行政区 WGS-84 边界多边形（GeoJSON），基于 PostGIS `ST_Contains` 做点到面匹配；重复到访不会重复计数。
- **359 处 5A 景区目录**：全国 5A 级景区静态目录（另含 2 条既有 4A 种子），支持按等级、省份与打卡状态筛选。
- **39 条高铁与 27 条国道目录**：交通线路打卡校验与目录接口，足迹统计会剔除无效线路编码。
- **首页聚合**：`/api/china/home-dashboard/` 一次返回下一段行程、近两日交通/住宿/预约日程、预算摘要与足迹摘要，各子模块独立降级、互不阻塞。
- **天气与行前清单代理**：`/api/china/weather/` 聚合高德实况与预报并做分级缓存；`/api/china/packing-templates/` 提供 6 套国内行前清单模板。
- **地图代理**：`/api/china/map/search/` 与 `/api/china/map/reverse/` 封装高德 POI 搜索与逆地理编码，自动处理 WGS-84 ↔ GCJ-02 坐标转换，上游不可用时回退到 OSM 并标记 `degraded`。
- **行程扩展与人民币预算**：按天行程、交通、住宿、笔记、清单扩展接口；旅行预算与费用以人民币（CNY）整数分记账，支持分类限额与实时汇总。
- **健康检查**：`/api/china/health/` 返回扩展状态与 PostGIS 可用性。

## 🚀 自托管部署

### 环境要求

- Docker Engine + Docker Compose v2
- PostgreSQL 16 + PostGIS 3.5（仓库根目录 `docker-compose.yml` 已内置 `postgis/postgis:16-3.5`）
- 首次启动建议至少 2 GB 内存

### 配置环境变量

```bash
cp .env.example .env
```

按需修改 `.env` 中的关键项：

| 变量 | 说明 |
| --- | --- |
| `POSTGRES_PASSWORD` | 数据库密码（必填，请改成强密码） |
| `SITE_URL` | 对外访问地址，例如 `https://your-server.example.com` |
| `HOST_PORT` | 宿主机映射端口（默认 `8015`） |
| `DJANGO_ADMIN_USERNAME` / `DJANGO_ADMIN_PASSWORD` | 首次启动管理员账号；密码留空则随机生成并打印在日志中 |
| `AMAP_API_KEY` | 高德 Web 服务 Key，供 `china_ext` 天气代理与地图代理使用；未配置时地图搜索/逆地理编码回退 OSM，天气接口返回降级提示。请填入你自己的 Key，不要提交到仓库 |

### 启动与数据库迁移

仓库根目录的 `docker-compose.yml` 默认拉取上游预构建镜像；要运行本仓库的中国定制代码，请叠加 `docker-compose.china.yml`，用本仓库 `docker/Dockerfile` 在本地构建 `aio` 镜像后启动：

```bash
# 构建包含 china_ext 的中国定制镜像并启动（数据库迁移由容器入口自动执行：python manage.py migrate）
docker compose -f docker-compose.yml -f docker-compose.china.yml up -d --build
```

首次启动后，容器入口会自动执行 `python manage.py migrate`、创建管理员并拉取国家/地区数据；管理员初始密码若未在 `.env` 中设置，会随机生成并打印在 `docker compose logs app` 中。

如需手动执行迁移（例如在容器内或本地开发环境）：

```bash
# 容器内（工作目录 /code）
python manage.py migrate

# 本地源码环境（工作目录 backend/server）
python manage.py migrate
```

### 一键幂等导入静态数据

`china_ext` 的行政区划、景区与交通目录不会随迁移自动写入，需执行一次幂等导入命令（可重复执行，按 `adcode` / `code` 更新既有记录）：

```bash
# 容器内（工作目录 /code）
python manage.py import_china_static_data

# 本地源码环境（工作目录 backend/server）
python manage.py import_china_static_data
```

该命令会导入 `china_ext/data/` 下的 34 省级行政区边界与中心点、359 处 5A 景区及 2 条 4A 种子、39 条高铁与 27 条国道目录。可用以下命令在不依赖 Django 与数据库的情况下校验静态数据：

```bash
python3 china_ext/data/validate_static_data.py
```

如需从已有地点回填省市县级足迹，可执行：

```bash
python manage.py backfill_china_footprints --batch-size 500
```

## 📄 数据来源与协议

- `backend/server/china_ext/data/china_regions.geojson.meta.json` 完整记录了省界多边形的数据来源（DataV.GeoAtlas / AMap Open Platform）、服务条款链接、坐标系（WGS-84）、SHA-256 校验和与 GCJ-02 → WGS-84 转换说明。
- 景区目录与交通目录的来源、版本与许可信息分别记录在 `scenic_spots.json` 与 `transport_catalog.json` 的 `meta` 字段中，详见 `backend/server/china_ext/data/README.md`。

## 🙏 上游致谢与协议

本项目基于 [seanmorley15/AdventureLog](https://github.com/seanmorley15/AdventureLog) 深度定制，遵循上游 **GNU General Public License v3.0**，完整协议见 [LICENSE](LICENSE)。感谢上游作者 Sean Morley 与 AdventureLog 社区。

---

<a id="english-readme"></a>

## English README

<div align="center">

<img src="brand/adventurelog.png" alt="AdventureLog logo" width="120" />

# AdventureLog

**The ultimate travel companion — log where you've been, plan what's next, and see your whole world on one map.**

[![License: GPL v3](https://img.shields.io/badge/License-GPLv3-blue.svg)](LICENSE)
[![Docker](https://img.shields.io/badge/Docker-Ready-2496ED?logo=docker&logoColor=white)](https://adventurelog.app/docs/install/getting_started.html)
[![Self-Hosted](https://img.shields.io/badge/Self--Hosted-Yes-success)](https://adventurelog.app/docs/install/getting_started.html)
[![Discord](https://img.shields.io/badge/Discord-Join-5865F2?logo=discord&logoColor=white)](https://discord.gg/wRbQ9Egr8C)
[![GitHub stars](https://img.shields.io/github/stars/seanmorley15/AdventureLog?style=social)](https://github.com/seanmorley15/AdventureLog/stargazers)

[Live Demo](https://demo.adventurelog.app) · [**Get Started**](https://adventurelog.app/docs/install/getting_started.html) · [Quick Install](#quick-start) · [Documentation](https://adventurelog.app) · [Discord](https://discord.gg/wRbQ9Egr8C) · [Support the project](https://seanmorley.com/sponsor)

<br />

<table>
  <tr>
    <td align="center" width="25%">
      <strong>📍 Log travel experiences</strong><br />
      Locations, visits, photos, trails &amp; activities
    </td>
    <td align="center" width="25%">
      <strong>✈️ Plan trips</strong><br />
      Itineraries, checklists, calendar &amp; shared planning
    </td>
    <td align="center" width="25%">
      <strong>🌍 Track the world</strong><br />
      Countries, regions, cities &amp; travel stats
    </td>
    <td align="center" width="25%">
      <strong>🔒 Own your data</strong><br />
      Open source, self-hosted, GPL-3.0
    </td>
  </tr>
</table>

</div>

<br />

## What is AdventureLog?

AdventureLog is a **modern open-source travel companion**. Pin every place you've visited, build multi-day trip itineraries, mark countries and regions on an interactive world map, and collaborate with the people you travel with. It integrates with your existing tools and services to help you plan your next unforgettable adventure.

Built for travelers who want to track, plan, and remember their travel experiences.

## See it in action

<p align="center">
  <picture>
    <source media="(prefers-color-scheme: dark)" srcset="brand/screenshots/map-dark.webp" />
    <img src="brand/screenshots/map-light.webp" alt="Interactive world map with location pins and visit filters" width="100%" />
  </picture>
  <br />
  <em>Interactive world map — every location, visit status, and filter at a glance</em>
</p>

<table>
  <tr>
    <td width="50%" align="center">
      <picture>
        <source media="(prefers-color-scheme: dark)" srcset="brand/screenshots/locations-dark.webp" />
        <img src="brand/screenshots/locations-light.webp" alt="Location list with filters and categories" width="100%" />
      </picture>
      <br />
      <strong>Locations</strong> — browse, filter, categorize &amp; organize
    </td>
    <td width="50%" align="center">
      <picture>
        <source media="(prefers-color-scheme: dark)" srcset="brand/screenshots/dashboard-dark.webp" />
        <img src="brand/screenshots/dashboard-light.webp" alt="Travel statistics dashboard" width="100%" />
      </picture>
      <br />
      <strong>Dashboard</strong> — travel stats, progress &amp; milestones
    </td>
  </tr>
</table>

<p align="center">
  <picture>
    <source media="(prefers-color-scheme: dark)" srcset="brand/screenshots/trip-dark.webp" />
    <img src="brand/screenshots/trip-light.webp" alt="Trip itinerary planner with daily activities and lodging" width="100%" />
  </picture>
  <br />
  <strong>Trip planning</strong> — itineraries, notes &amp; daily activities
</p>

<table>
  <tr>
    <td width="50%" align="center">
      <picture>
        <source media="(prefers-color-scheme: dark)" srcset="brand/screenshots/world-dark.webp" />
        <img src="brand/screenshots/world-light.webp" alt="World travel book with countries visited" width="100%" />
      </picture>
      <br />
      <strong>World travel</strong> — countries, regions &amp; cities
    </td>
    <td width="50%" align="center">
      <picture>
        <source media="(prefers-color-scheme: dark)" srcset="brand/screenshots/trip-stats-dark.webp" />
        <img src="brand/screenshots/trip-stats-light.webp" alt="Trip statistics with geographic breakdown and timeline" width="100%" />
      </picture>
      <br />
      <strong>Trip stats</strong> — costs, geography &amp; per-trip milestones
    </td>
  </tr>
</table>

<details>
<summary><strong>More screenshots</strong></summary>
<br />

<p align="center">
  <picture>
    <source media="(prefers-color-scheme: dark)" srcset="brand/screenshots/place-dark.webp" />
    <img src="brand/screenshots/place-light.webp" alt="Location detail view with notes and rating" width="100%" />
  </picture>
  <br /><em>Rich location details — dates, notes, ratings &amp; visit history</em>
</p>

<p align="center">
  <picture>
    <source media="(prefers-color-scheme: dark)" srcset="brand/screenshots/map-satellite-dark.webp" />
    <img src="brand/screenshots/map-satellite-light.webp" alt="3D satellite map view of travel locations" width="100%" />
  </picture>
  <br /><em>3D satellite view — explore your travel history immersively</em>
</p>

<p align="center">
  <picture>
    <source media="(prefers-color-scheme: dark)" srcset="brand/screenshots/regions-dark.webp" />
    <img src="brand/screenshots/regions-light.webp" alt="Regional map for tracking sub-country travel" width="100%" />
  </picture>
  <br /><em>Regions — drill into states, provinces &amp; territories</em>
</p>

</details>

## Features

|     | Feature                 | What you get                                                                                  |
| --- | ----------------------- | --------------------------------------------------------------------------------------------- |
| 📍  | **Locations & visits**  | Pin locations on the map with dates, notes, photos, categories, tags, and multi-visit history |
| 🗺️  | **Interactive map**     | Filter by visited / planned, add locations by click, 2D & 3D views                            |
| ✈️  | **Trip itineraries**    | Plan trips day by day with flights, lodging, notes, checklists, recommendations & a printable Trip Book |
| 🤝  | **Collaboration**       | Invite editors or viewers, share guest links, comment on the plan & publish travel stories    |
| 🌍  | **World travel book**   | Track countries, regions, and cities — with stats and progress milestones                     |
| 🥾  | **Trails & activities** | Attach trails and log activities from GPX, FIT, TCX, KML & KMZ files, with distance & elevation |
| 🔍  | **Search & organize**   | Full-text search, custom categories, public/private visibility                                |
| 🔐  | **Security**            | MFA, API keys, social auth (GitHub, Authentik, Authelia, Pocket ID & any OIDC provider)                                  |

### Integrations

Connect the tools you already use:

| Integration                                                                                 | Purpose                                         |
| ------------------------------------------------------------------------------------------- | ----------------------------------------------- |
| [**Immich**](https://adventurelog.app/docs/configuration/immich_integration.html)           | Link photos from your self-hosted media library |
| [**Strava**](https://adventurelog.app/docs/configuration/strava_integration.html)           | Import activities with GPX tracks & stats       |
| [**Endurain**](https://adventurelog.app/docs/configuration/endurain_integration.html)       | Import activities with GPX tracks & stats       |
| [**Wanderer**](https://adventurelog.app/docs/configuration/wanderer_integration.html)       | Attach trails with distance & elevation data    |
| [**Google Maps**](https://adventurelog.app/docs/configuration/google_maps_integration.html) | Geocoding & location search                     |

## Why AdventureLog?

|                   | **AdventureLog**                                 | Typical closed travel apps  |
| ----------------- | ------------------------------------------------ | --------------------------- |
| **Ownership**     | Your data on your server                         | Locked in a vendor cloud    |
| **Cost**          | Free to self-host (GPL-3.0)                      | Subscriptions & upsells     |
| **Privacy**       | You control access & sharing                     | Opaque data policies        |
| **Customization** | Open source — extend & integrate                 | Fixed feature set           |
| **Scope**         | Locations, itineraries & world travel in one app | Split across multiple tools |

## Quick start

Not sure which setup fits you? The **[Getting Started guide](https://adventurelog.app/docs/install/getting_started.html)** covers every install path — Docker, homelab NAS, Kubernetes, reverse proxies, and more.

The fastest way to get running — one container, one port:

```bash
curl -sSL https://get.adventurelog.app | bash
```

Or follow the [Standard Deployment guide](https://adventurelog.app/docs/install/standard.html) for Docker Compose.

**Requirements:** Docker Engine + Compose v2 · 2 GB RAM on first boot · Linux, VPS, homelab, or macOS

| I want to…                            | Guide                                                                             |
| ------------------------------------- | --------------------------------------------------------------------------------- |
| See all install options               | [**Getting Started**](https://adventurelog.app/docs/install/getting_started.html) |
| Try before installing                 | [Live demo](https://demo.adventurelog.app)                                        |
| One-command install                   | [Quick Start Installer](https://adventurelog.app/docs/install/quick_start.html)   |
| Deploy on Proxmox / Synology / Unraid | [Platform guides](https://adventurelog.app/docs/install/getting_started.html)     |
| Run on Kubernetes                     | [Kustomize guide](https://adventurelog.app/docs/install/kustomize.html)           |
| Learn the app                         | [Usage guide](https://adventurelog.app/docs/usage/usage.html)                     |

> **First login:** the username is `admin`. The password is generated on first start and printed once in the logs (`docker compose logs app | grep -A3 "Admin username"`), or shown by the Quick Start Installer. There is no default password. See [First Steps](https://adventurelog.app/docs/install/first_steps.html).

## Tech stack

<details>
<summary><strong>Frontend</strong></summary>

- [SvelteKit](https://svelte.dev/)
- [Tailwind CSS](https://tailwindcss.com/) + [DaisyUI](https://daisyui.com/)
- [Svelte MapLibre](https://github.com/dimfeld/svelte-maplibre/) (MapLibre GL)

</details>

<details>
<summary><strong>Backend</strong></summary>

- [Django](https://www.djangoproject.com/) + [Django REST Framework](https://www.django-rest-framework.org/)
- [PostGIS](https://postgis.net/) / PostgreSQL
- [AllAuth](https://allauth.org/)

</details>

<details>
<summary><strong>Deployment</strong></summary>

- Docker & Docker Compose (recommended)
- Kubernetes (Kustomize)
- Reverse proxy guides for [Nginx](https://adventurelog.app/docs/install/nginx_proxy_manager.html), [Traefik](https://adventurelog.app/docs/install/traefik.html) & [Caddy](https://adventurelog.app/docs/install/caddy.html)

</details>

## Roadmap

Track what's coming next on the [public roadmap →](https://github.com/users/seanmorley15/projects/5)

## Contributing

Contributions are welcome! See [`CONTRIBUTING.md`](CONTRIBUTING.md) to get started.

<a href="https://github.com/seanmorley15/AdventureLog/graphs/contributors">
  <img src="https://contrib.rocks/image?repo=seanmorley15/AdventureLog" alt="Contributors" />
</a>

### Translation

Help translate AdventureLog on [Weblate](https://hosted.weblate.org/projects/adventurelog/):

<a href="https://hosted.weblate.org/engage/adventurelog/">
  <img src="https://hosted.weblate.org/widget/adventurelog/multi-auto.svg" alt="Translation status" />
</a>

## License

Distributed under the [GNU General Public License v3.0](LICENSE).

## About the creator

**[Sean Morley](https://seanmorley.com)** — I'm an Electrical Engineering student at UConn, an open-source developer, and an avid traveler. AdventureLog started as my simple idea to track where I've been and grew into a full travel companion built for people who love exploring the world. I'm passionate about open-source software and building tools that solve real problems for real people. **Feel free to reach out to me directly via the info on my website if you have any questions or feedback! :)**

Want the full origin story? Read the [Development Timeline](https://adventurelog.app/docs/changelogs/development_timeline.html).

## Acknowledgements

- Logo design by [jacobaulin](https://github.com/jacobaulin)
- World geography data from [dr5hn/countries-states-cities-database](https://github.com/dr5hn/countries-states-cities-database)

## Supporters

AdventureLog is built and maintained as an open-source project. These supporters help make continued development possible.

### Individual supporters

Huge thanks to Veymax, [Mathias Ponnwitz](https://github.com/Solution-Partner-Mathias-Ponnwitz), [nebriv](https://github.com/nebriv), [Miguel Cruz](https://github.com/Tokynet), and [Victor Butler](https://x.com/victor_butler).

### Become a supporter

Your support funds new features, infrastructure, and continued open-source development.

**[Become a Sponsor →](https://seanmorley.com/sponsor)**

<div align="center">

**Happy travels!**

[⭐ Star us on GitHub](https://github.com/seanmorley15/AdventureLog/stargazers) · [Get Started](https://adventurelog.app/docs/install/getting_started.html) · [Report a bug](https://github.com/seanmorley15/AdventureLog/issues) · [Join Discord](https://discord.gg/wRbQ9Egr8C)

</div>
