#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
OpenDota: выгрузка последних матчей по каждому рейтингу в отдельные CSV.

Что делает скрипт
-----------------
Для каждого рейтинга (Herald, Guardian, Crusader, Archon, Legend, Ancient,
Divine, Immortal) собирает последние N матчей (по умолчанию 20 000) и
сохраняет их в отдельный файл: herald.csv, guardian.csv, ... immortal.csv.

Берутся только матчи последних двух патчей (по умолчанию 7.41 и 7.40).
Патч определяется по start_time матча (через /api/constants/patch), матчи
старше самого раннего из выбранных патчей отбрасываются. Матчи новее самого
нового из выбранных патчей (например, вышедшего 7.42) тоже отбрасываются:
верхней границей служит start_time следующего за ним патча.

Чтобы не пролистывать тысячи матчей более нового патча, сбор на свежем старте
сразу переводится на начало нужного патча: find_patch_boundary() бинарным
поиском по match_id находит первый матч с start_time < верхней границы и
подставляет его в less_than_match_id.

Валидные матчи
--------------
В CSV попадают только матчи, которые одновременно удовлетворяют условиям:
    * длительность не меньше 20 минут (duration >= 1200 сек, --min-duration);
    * никто из игроков не покинул игру (leaver_status < 2 у всех десяти);
    * матч прошёл в европейском регионе или СНГ: EUROPE, STOCKHOLM,
      AUSTRIA, WARSAW (см. --regions), регион вычисляется по cluster матча;
    * полный состав 5x5, у всех игроков известен герой (hero_id != 0);
    * патч входит в выбранные, Turbo исключён (если не --include-turbo);
    * матч рейтинговый: lobby_type == 7 (если не --include-unranked).

Проверка «никто не покинул игру» и точная длительность берутся из
GET /api/matches/<id> (поле players[].leaver_status, duration, region).
Запрос делается только для матчей, прошедших дешёвые проверки по данным
/publicMatches, поэтому лишних обращений немного. Если API недоступен,
скрипт ждёт его восстановления (пауза растёт до 5 минут), а не отбрасывает
матчи.

Источник данных
---------------
Основной поток — GET /api/publicMatches:
    ?min_rank=<m>&max_rank=<M>[&less_than_match_id=<id>]
Он отдаёт постранично по 100 матчей (назад во времени через
less_than_match_id): match_id, radiant_win, start_time, duration,
game_mode, cluster, radiant_team = [hero_id, ...], dire_team = [hero_id, ...].
Этого хватает для дешёвых проверок (патч, Turbo, состав, герои,
длительность, регион по cluster).

С флагом --explorer страницы матчей берутся не из /api/publicMatches, а через
SQL-доступ OpenDota: GET /api/explorer?sql=<query>. Запрос собирается по тем же
условиям отбора, что и у /publicMatches (рейтинг, курсор match_id, патч по
start_time, Turbo, lobby_type, длительность, кластеры регионов), поэтому
отбраковка на клиенте остаётся прежней, но меньше матчей доходит до клиента.

Детали матча (GET /api/matches/<id>) запрашиваются только для кандидатов,
прошедших дешёвые проверки: оттуда берутся players[].leaver_status,
точная duration, region, порядок пиков (picks_bans) и статистика героев
(players[].lane / lane_role / net_worth / last_hits / hero_damage / ...).

Колонки CSV
-----------
    match_id, radiant_win,
    radiant_1..radiant_5,   # 5 героев Radiant (имя героя, напр. ancient_apparition)
    dire_1..dire_5,         # 5 героев Dire (имя героя)
    patch,                  # "7.40" или "7.41"
    duration,               # длительность матча в секундах (>= 1200)
    region,                 # EUROPE / STOCKHOLM / AUSTRIA / WARSAW
    pick_1..pick_10,        # герои в порядке пиков (из details.picks_bans)
    radiant_<stat>_1..5,    # статистика героев Radiant (см. ниже)
    dire_<stat>_1..5        # статистика героев Dire

Статистика героев (<stat>, по одной колонке на каждого из 5 героев команды,
порядок совпадает с radiant_1..5 / dire_1..5):
    lane                 — линия, на которую пошёл герой: bottom / mid / top;
    lane_role            — роль на линии: safe / mid / off / jungle;
    networth             — нетворс в конце игры (net_worth);
    creeps               — крипов зафармлено (last_hits);
    damage_to_hero       — суммарный урон по вражеским героям (hero_damage);
    damage_to_building   — суммарный урон по строениям (tower_damage);
    heal                 — восстановлено HP союзникам (hero_healing);
    kills_per_min        — убийств в минуту;
    gold_spent           — потрачено золота;
    actions_per_min      — действий в минуту;
    hero_variant         — вариант/фасет героя (hero_variant);
    rank_tier            — rank_tier игрока (медаль + звёзды);
    party_size           — размер группы игрока при входе в игру;
    leaver_status        — статус ливера (0 — в игре до конца);
    is_radiant           — 1, если герой играл за Radiant, иначе 0;
    item_0..item_5       — предметы в слотах инвентаря (id предмета);
    item_neutral         — нейтральный предмет (id предмета);
    ability_upgrades_arr — порядок прокачки способностей (id через «|»).

lane и lane_role OpenDota вычисляет только при полном разборе реплея. У
свежих матчей из /publicMatches разбора обычно нет, поэтому эти поля пустые;
флаг --request-parse ставит такие матчи в очередь на парсинг OpenDota
(POST /request/<id>), после чего их данные подтянутся при повторном сборе.
Остальные поля (нетворс, крипы, урон, хил, KPM, золото, предметы, ранг,
party_size, leaver_status, is_radiant, hero_variant, ability_upgrades_arr)
есть и без реплей-парсинга.

Имена героев пишутся в нижнем регистре, через нижнее подчёркивание, на
английском (например, ancient_apparition); берутся из поля name эндпоинта
/heroes с префиксом npc_dota_hero_.

Порядок пиков берётся из picks_bans: OpenDota отдаёт его и для нераспарсенных
матчей (данные из GC), поэтому порядок пиков доступен почти всегда. Из списка
пиков оставляются только герои, реально сыгранные в матче (игрок мог сменить
выбор), так что pick_1..pick_10 — это 10 финальных пиков по порядку.

Надёжность
----------
* Между запросами выдерживается пауза (rate limit OpenDota ~60 req/min без
  ключа) — параметр --delay.
* Все сетевые ошибки, таймауты, 429 и 5xx обрабатываются ретраями с
  экспоненциальной паузой; падения скрипта нет.
* Если страницу так и не удалось получить — сбор этого рейтинга аккуратно
  завершается, остальные рейтинги продолжают собираться.
* Строки пишутся в CSV сразу (flush), поэтому Ctrl+C не теряет прогресс.
* Детали матча запрашиваются только для кандидатов, прошедших дешёвые
  проверки. Пока API недоступен (5xx, таймауты, 429), скрипт ждёт.

Продолжение после прерывания
----------------------------
Рядом с каждым csv в той же папке лежит <rank>.state.json — состояние сбора:
курсор пагинации less_than_match_id, сколько матчей просмотрено (scanned) и
сколько строк записано в csv (written), накопленная статистика отбраковки и
отпечаток условий сбора. Строки дописываются в конец csv, состояние
сохраняется после каждой страницы, поэтому Ctrl+C, обрыв сети или падение
не теряют прогресс.

Повторный запуск с теми же аргументами продолжает с того же места: матчи,
уже записанные в csv, повторно не пишутся (их match_id читаются из csv при
старте), новые строки дописываются в конец файла. Пропущенные матчи нигде не
хранятся — помнится только их количество (scanned - written), чтобы было
видно, сколько просмотрено и сколько отброшено по условиям.

Папка --out-dir хранит и csv, и файлы состояния, поэтому можно вести
несколько независимых сборок: разные папки — разные состояния, продолжать
можно в любой из них. Если условия сбора изменились (патчи, регионы,
--min-duration, --include-turbo, --include-unranked, рейтинги, --no-picks)
или csv обрезан, запуск останавливается с ошибкой: продолжайте в другой
папке либо начните заново с флагом --fresh (старые файлы переименовываются
в *.bak.<timestamp>).

Примеры запуска
---------------
    python3 fetch_matches.py                        # все рейтинги, 20 000 каждый
    python3 fetch_matches.py --target 500           # быстрый тест
    python3 fetch_matches.py --ranks herald divine
    python3 fetch_matches.py --include-turbo        # включить Turbo (game_mode 23)
    python3 fetch_matches.py --min-duration 1200    # минимум 20 минут (по умолчанию)
    python3 fetch_matches.py --regions EUROPE STOCKHOLM    # только эти регионы
    python3 fetch_matches.py --no-picks             # без колонок порядка пиков
    python3 fetch_matches.py --request-parse        # просить OpenDota распарсить матчи
    python3 fetch_matches.py --include-unranked     # включить нерейтинговые лобби
    python3 fetch_matches.py --fresh                # начать сбор заново
    python3 fetch_matches.py --explorer             # страницы через /api/explorer (SQL)
    OPENDOTA_API_KEY=xxxx python3 fetch_matches.py  # с ключом API
"""

import argparse
import csv
import json
import os
import sys
import time
from collections import Counter
from datetime import datetime

import requests

BASE_URL = "https://api.opendota.com/api"
PUBLIC_MATCHES_URL = f"{BASE_URL}/publicMatches"
PATCHES_URL = f"{BASE_URL}/constants/patch"
HEROES_URL = f"{BASE_URL}/heroes"
MATCH_URL = f"{BASE_URL}/matches"          # /matches/<id> — детали матча
REQUEST_PARSE_URL = f"{BASE_URL}/request"  # POST /request/<id> — очередь парсинга
EXPLORER_URL = f"{BASE_URL}/explorer"      # /explorer?sql=<query> — SQL-доступ к БД

# --- Параметры сети / rate limit -------------------------------------------
REQUEST_DELAY = 1.1        # пауза между запросами, сек (~54 req/min < лимита 60)
REQUEST_TIMEOUT = 30       # таймаут одного запроса, сек
MAX_RETRIES = 5            # число попыток на один запрос
RETRY_BACKOFF = 5.0        # базовая пауза между попытками (растёт экспоненциально)
API_WAIT_BASE = 15.0       # первая пауза ожидания восстановления API, сек
API_WAIT_MAX = 300.0       # максимальная пауза ожидания API, сек

# --- Параметры выгрузки -----------------------------------------------------
PAGE_SIZE = 100            # publicMatches всегда отдаёт максимум 100 матчей
TARGET_DEFAULT = 20000     # сколько матчей собирать на каждый рейтинг
PATCH_NAMES_DEFAULT = ("7.41", "7.40")   # последние два патча
TURBO_GAME_MODE = 23       # game_mode 23 == Turbo
MIN_DURATION_DEFAULT = 20 * 60    # валидный матч длится не меньше 20 минут
LEAVER_ABANDON_THRESHOLD = 2      # leaver_status >= 2 => игрок покинул игру
FULL_SQUAD = 10                   # в валидном матче ровно 10 игроков
RANKED_LOBBY_TYPE = 7             # lobby_type 7 == Ranked Matchmaking
PICK_COUNT = 10                   # в матче 5x5 ровно 10 пиков героев

# Резервные значения start_time патчей (если /constants/patch недоступен).
# Значения получены из https://api.opendota.com/api/constants/patch
PATCH_FALLBACK = {"7.40": 1765846240, "7.41": 1774313459, "7.42": 1795037287}

# --- Регионы ----------------------------------------------------------------
# Маппинг cluster -> region_id взят из odota/dotaconstants build/cluster.json,
# названия регионов — из build/region.json. Сам OpenDota регион в матче не
# хранит: он вычисляется из cluster, поэтому таблица зашита в скрипт.
CLUSTER_REGION = {
    111: 1, 112: 1, 113: 1, 114: 1, 117: 1, 118: 1,          # US WEST
    121: 2, 122: 2, 123: 2, 124: 2,                          # US EAST
    131: 3, 132: 3, 133: 3, 134: 3, 135: 3, 136: 3,
    137: 3, 138: 3,                                          # EUROPE
    141: 19, 142: 19, 143: 19, 144: 19, 145: 19,             # JAPAN
    151: 5, 152: 5, 153: 5, 154: 5, 155: 5, 156: 5,          # SINGAPORE
    161: 6, 162: 6, 163: 6,                                  # DUBAI
    171: 7, 172: 7,                                          # AUSTRALIA
    181: 8, 182: 8, 183: 8, 184: 8, 185: 8, 186: 8,
    187: 8, 188: 8,                                          # STOCKHOLM
    189: 28,                                                 # WARSAW
    191: 9, 192: 9, 193: 9,                                  # AUSTRIA
    200: 10, 201: 10, 202: 10, 203: 10, 204: 10,             # BRAZIL
    211: 11, 212: 11, 213: 11, 214: 11,                      # SOUTHAFRICA
    221: 12, 222: 12, 223: 18, 224: 12, 225: 17, 227: 20,    # Китай (PW)
    231: 13, 232: 25, 235: 13, 236: 13,                      # Китай (PW UNICOM)
    241: 14, 242: 14,                                        # CHILE
    251: 15,                                                 # PERU
    261: 16,                                                 # INDIA
    271: 3, 272: 3, 273: 3, 274: 3,                          # EUROPE
    346: 38, 347: 38,                                        # ARGENTINA
    381: 15, 382: 15,                                        # PERU
    410: 2, 412: 2,                                          # US EAST
}

REGION_NAMES = {
    1: "US WEST", 2: "US EAST", 3: "EUROPE", 5: "SINGAPORE", 6: "DUBAI",
    7: "AUSTRALIA", 8: "STOCKHOLM", 9: "AUSTRIA", 10: "BRAZIL",
    11: "SOUTHAFRICA", 12: "PW TELECOM SHANGHAI", 13: "PW UNICOM", 14: "CHILE",
    15: "PERU", 16: "INDIA", 17: "PW TELECOM GUANGDONG",
    18: "PW TELECOM ZHEJIANG", 19: "JAPAN", 20: "PW TELECOM WUHAN",
    24: "HONG KONG", 25: "PW UNICOM TIANJIN", 27: "US NORTH CENTRAL",
    28: "WARSAW", 31: "US SOUTH CENTRAL", 37: "TAIWAN", 38: "ARGENTINA",
}

# Европа + СНГ (СНГ-игроки играют на европейских кластерах).
VALID_REGIONS_DEFAULT = ("EUROPE", "STOCKHOLM", "AUSTRIA", "WARSAW")


RANKS = [
    ("herald", 10, 15),
    ("guardian", 20, 25),
    ("crusader", 30, 35),
    ("archon", 40, 45),
    ("legend", 50, 55),
    ("ancient", 60, 65),
    ("divine", 70, 75),
    ("immortal", 80, 85),
]
RANK_NAMES = [r[0] for r in RANKS]

# --- Колонки CSV ------------------------------------------------------------
#   match_id, radiant_win,
#   radiant_1..5, dire_1..5         — 5 героев Radiant и 5 героев Dire (по слотам)
#   patch, duration, region
#   pick_1..pick_10                 — герои в порядке пиков (из picks_bans)
#   radiant_<stat>_1..5, dire_<stat>_1..5 — статистика героев (см. STAT_FIELDS);
#                                        только для распарсенных матчей, иначе пусто
HERO_COLUMNS = (
    [f"radiant_{i}" for i in range(1, 6)]
    + [f"dire_{i}" for i in range(1, 6)]
)
PICK_COLUMNS = [f"pick_{i}" for i in range(1, PICK_COUNT + 1)]

# Кодировки OpenDota (сняты с реального распарсенного матча).
#   lane:      1 = bottom, 2 = mid, 3 = top (физическая линия);
#   lane_role: 1 = safe, 2 = mid, 3 = off, 4 = jungle (роль на линии).
# Оба поля OpenDota заполняет только для матчей, полностью распарсенных по
# реплею; для остальных значений нет (в CSV — пусто).
LANE_NAMES = {1: "bottom", 2: "mid", 3: "top"}
LANE_ROLE_NAMES = {1: "safe", 2: "mid", 3: "off", 4: "jungle"}

# --- Форматирование значений статистики ------------------------------------
def _fmt_identity(value):
    return value


def _fmt_lane(value):
    return LANE_NAMES.get(value, "")


def _fmt_lane_role(value):
    return LANE_ROLE_NAMES.get(value, "")


def _fmt_bool01(value):
    if value is None:
        return ""
    return 1 if value else 0


def _fmt_list(value):
    """Список -> строка через '|' (например, ability_upgrades_arr)."""
    if not value:
        return ""
    return "|".join(str(item) for item in value)


# Поля статистики героев: (суффикс колонки, ключ из details.players[], форматтер).
# По каждому полю пишутся 5 колонок Radiant и 5 колонок Dire.
STAT_FIELDS = (
    ("lane", "lane", _fmt_lane),
    ("lane_role", "lane_role", _fmt_lane_role),
    ("networth", "net_worth", _fmt_identity),
    ("creeps", "last_hits", _fmt_identity),
    ("damage_to_hero", "hero_damage", _fmt_identity),
    ("damage_to_building", "tower_damage", _fmt_identity),
    ("heal", "hero_healing", _fmt_identity),
    ("kills_per_min", "kills_per_min", _fmt_identity),
    ("gold_spent", "gold_spent", _fmt_identity),
    ("actions_per_min", "actions_per_min", _fmt_identity),
    ("hero_variant", "hero_variant", _fmt_identity),
    ("rank_tier", "rank_tier", _fmt_identity),
    ("party_size", "party_size", _fmt_identity),
    ("leaver_status", "leaver_status", _fmt_identity),
    ("is_radiant", "isRadiant", _fmt_bool01),
    ("item_0", "item_0", _fmt_identity),
    ("item_1", "item_1", _fmt_identity),
    ("item_2", "item_2", _fmt_identity),
    ("item_3", "item_3", _fmt_identity),
    ("item_4", "item_4", _fmt_identity),
    ("item_5", "item_5", _fmt_identity),
    ("item_neutral", "item_neutral", _fmt_identity),
    ("ability_upgrades_arr", "ability_upgrades_arr", _fmt_list),
)
STAT_COLUMNS = [
    f"{team}_{suffix}_{i}"
    for suffix, _, _ in STAT_FIELDS
    for team in ("radiant", "dire")
    for i in range(1, 6)
]


def build_header(with_picks=True):
    """Заголовок CSV в зависимости от того, какие доп. колонки включены."""
    header = (["match_id", "radiant_win"] + HERO_COLUMNS
              + ["patch", "duration", "region"])
    if with_picks:
        header += PICK_COLUMNS
    header += STAT_COLUMNS
    return header


# --- Состояние парсинга (sidecar-файл рядом с csv) ---------------------------
# В папке с csv лежит <rank>.state.json: курсор пагинации (less_than_match_id),
# сколько матчей уже просмотрено (scanned) и записано (written), накопленная
# статистика отбраковки и отпечаток условий сбора. Благодаря этому скрипт
# можно прервать и запустить снова — он продолжит с того же места и допишет
# новые строки в csv, не перезаписывая старые.
STATE_VERSION = 1
STATE_SUFFIX = ".state.json"


class StateMismatch(RuntimeError):
    """Сохранённое состояние не совместимо с текущим запуском."""


def state_path_for(out_dir, rank_name):
    """Путь к файлу состояния (та же папка, что и у csv)."""
    return os.path.join(out_dir, f"{rank_name}{STATE_SUFFIX}")


def config_fingerprint(min_rank, max_rank, patch_names, include_turbo,
                       min_duration, regions, allow_unknown_region,
                       ranked_only, with_picks):
    """Отпечаток условий сбора: по нему состояние проверяется при резюме."""
    return {
        "min_rank": int(min_rank),
        "max_rank": int(max_rank),
        "patches": sorted(patch_names),
        "include_turbo": bool(include_turbo),
        "min_duration": int(min_duration),
        "regions": sorted(regions),
        "allow_unknown_region": bool(allow_unknown_region),
        "ranked_only": bool(ranked_only),
        "with_picks": bool(with_picks),
    }


def load_state(path):
    """Читает состояние; None, если файла нет или он повреждён/устарел."""
    try:
        with open(path, encoding="utf-8") as fh:
            state = json.load(fh)
    except FileNotFoundError:
        return None
    except (OSError, ValueError) as exc:
        print(f"  ! состояние {os.path.basename(path)} не прочитано "
              f"({type(exc).__name__}: {exc}) — начинаю с нуля")
        return None
    if not isinstance(state, dict) or state.get("version") != STATE_VERSION:
        print(f"  ! состояние {os.path.basename(path)} устарело (version) — "
              f"начинаю с нуля")
        return None
    return state


def save_state(path, state):
    """Атомарно сохраняет состояние (запись в .tmp + os.replace)."""
    state["updated_at"] = datetime.now().isoformat(timespec="seconds")
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as fh:
        json.dump(state, fh, ensure_ascii=False, indent=2, sort_keys=True)
        fh.flush()
        os.fsync(fh.fileno())
    os.replace(tmp, path)


def count_csv_rows(path, with_picks=True):
    """(строк данных, совпадает ли заголовок, set match_id) из csv.

    Оборванная последняя строка (недописанная при обрыве) просто не считается.
    """
    try:
        fh = open(path, newline="", encoding="utf-8-sig")
    except FileNotFoundError:
        return 0, True, set()
    with fh:
        reader = csv.reader(fh)
        try:
            header = next(reader, None)
        except csv.Error:
            return 0, False, set()
        if header is None:
            return 0, True, set()
        header_ok = header == build_header(with_picks)
        rows, ids = 0, set()
        while True:
            try:
                row = next(reader, None)
            except csv.Error:
                break
            if row is None:
                break
            if not row:
                continue
            rows += 1
            try:
                ids.add(int(row[0]))
            except (TypeError, ValueError, IndexError):
                pass
        return rows, header_ok, ids


def backup_existing(*paths):
    """Переименовывает файлы в <имя>.bak.<timestamp> (режим --fresh)."""
    stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
    for path in paths:
        if os.path.exists(path):
            backup = f"{path}.bak.{stamp}"
            os.replace(path, backup)
            print(f"  → старый файл сохранён как {os.path.basename(backup)}")


def api_get_json(session, url, params=None, headers=None, timeout=REQUEST_TIMEOUT):
    """GET с ретраями. Возвращает (data, None) при успехе или (None, error)."""
    last_error = "неизвестная ошибка"
    for attempt in range(1, MAX_RETRIES + 1):
        try:
            resp = session.get(url, params=params, headers=headers,
                               timeout=timeout)
        except requests.RequestException as exc:
            last_error = f"{type(exc).__name__}: {exc}"
            print(f"      ! сеть ({attempt}/{MAX_RETRIES}): {last_error}")
        else:
            if resp.status_code == 200:
                try:
                    return resp.json(), None
                except ValueError as exc:
                    last_error = f"невалидный JSON: {exc}"
                    print(f"      ! {last_error} ({attempt}/{MAX_RETRIES})")
            elif resp.status_code == 429:
                retry_after = (resp.headers.get("Retry-After") or "").strip()
                wait = float(retry_after) if retry_after.replace(".", "", 1).isdigit() \
                    else RETRY_BACKOFF * attempt
                last_error = "HTTP 429 (rate limit)"
                print(f"      ! {last_error}, пауза {wait:.0f} с")
                time.sleep(wait)
                continue
            elif 500 <= resp.status_code < 600:
                last_error = f"HTTP {resp.status_code}"
                print(f"      ! сервер вернул {last_error} ({attempt}/{MAX_RETRIES})")
            else:
                last_error = f"HTTP {resp.status_code}: {resp.text[:120]}"
                print(f"      ! {last_error}")
                if resp.status_code in (400, 401, 403, 404):
                    return None, last_error

        if attempt < MAX_RETRIES:
            time.sleep(RETRY_BACKOFF * attempt)  # экспоненциальная пауза

    return None, last_error


def clusters_for_regions(regions):
    """Список cluster'ов, относящихся к выбранным регионам (для SQL-фильтра)."""
    wanted = {r.strip().upper() for r in regions}
    return sorted(cluster for cluster, region_id in CLUSTER_REGION.items()
                  if REGION_NAMES.get(region_id, "").upper() in wanted)


def build_explorer_sql(min_rank, max_rank, less_than=None, include_turbo=False,
                       min_duration=0, regions=VALID_REGIONS_DEFAULT,
                       allow_unknown_region=False, ranked_only=True,
                       start_from=None, start_before=None, limit=PAGE_SIZE):
    """SQL-запрос к public_matches для /api/explorer.

    Повторяет условия отбора обычного потока /publicMatches:
        * avg_rank_tier в диапазоне рейтинга (min_rank..max_rank);
        * пагинация назад по времени (match_id < less_than);
        * окно патчей по start_time (start_from <= start_time < start_before);
        * Turbo исключён (game_mode <> 23), если не include_turbo;
        * только рейтинговые лобби (lobby_type = 7), если ranked_only;
        * длительность не меньше min_duration;
        * кластеры только выбранных регионов (если unknown-кластеры не нужны).

    Возвращает строку SQL (значения подставляются как числа, без параметров,
    т.к. /api/explorer принимает только готовый текст запроса).
    """
    where = [
        f"avg_rank_tier >= {int(min_rank)}",
        f"avg_rank_tier <= {int(max_rank)}",
    ]
    if less_than is not None:
        where.append(f"match_id < {int(less_than)}")
    if start_from is not None:
        where.append(f"start_time >= {int(start_from)}")
    if start_before is not None:
        where.append(f"start_time < {int(start_before)}")
    if not include_turbo:
        where.append(f"game_mode <> {TURBO_GAME_MODE}")
    if ranked_only:
        where.append(f"lobby_type = {RANKED_LOBBY_TYPE}")
    if min_duration:
        where.append(f"duration >= {int(min_duration)}")
    if regions and not allow_unknown_region:
        clusters = clusters_for_regions(regions)
        if clusters:
            where.append("cluster IN (" + ", ".join(str(c) for c in clusters) + ")")

    return ("SELECT match_id, radiant_win, start_time, duration, game_mode, "
            "lobby_type, cluster, avg_rank_tier, radiant_team, dire_team "
            "FROM public_matches WHERE " + " AND ".join(where)
            + f" ORDER BY match_id DESC LIMIT {int(limit)}")


def explorer_query(session, headers, sql):
    """Строки SELECT через /api/explorer: (rows, None) или (None, error)."""
    data, err = api_get_json(session, EXPLORER_URL, params={"sql": sql},
                             headers=headers)
    if data is None:
        return None, err
    if isinstance(data, dict):
        rows = data.get("rows")
        if isinstance(rows, list):
            return rows, None
        return None, f"explorer: {data.get('error') or 'нет поля rows'}"
    return None, "explorer: неожиданный ответ"


def fetch_patch_starts(session, headers, patch_names):
    """Патчи для сбора и верхняя граница по времени начала матча.

    Возвращает (patch_starts, upper_bound):
        patch_starts — список (имя патча, start_epoch) от нового к старому;
        upper_bound  — start_time ближайшего патча, который новее самого нового
                       из запрошенных, или None, если новее запрошенных патчей
                       ещё нет. Матчи с start_time >= upper_bound относятся к
                       более новому патчу и должны отбрасываться.
    """
    data, err = api_get_json(session, PATCHES_URL, headers=headers)
    mapping = {}
    if isinstance(data, list):
        for item in data:
            name, date = item.get("name"), item.get("date")
            if not name or not date:
                continue
            try:
                epoch = int(datetime.fromisoformat(
                    date.replace("Z", "+00:00")).timestamp())
            except ValueError:
                continue
            mapping[name] = epoch

    if not mapping:
        print(f"  ! не удалось получить /constants/patch ({err}); "
              f"использую резервные значения")
        mapping = dict(PATCH_FALLBACK)

    result = []
    for name in patch_names:
        if name in mapping:
            result.append((name, mapping[name]))
        else:
            print(f"  ! патч {name} не найден в /constants/patch — пропускаю")
    result.sort(key=lambda item: item[1], reverse=True)
    if not result:
        return result, None

    # Верхняя граница: ближайший патч, который новее самого нового из выбранных.
    # /constants/patch отдаёт все патчи, поэтому матчи из нового патча (например,
    # 7.42) не будут ошибочно приписаны к последнему собираемому (7.41).
    newest_requested = result[0][1]
    newer_starts = [epoch for epoch in mapping.values()
                    if epoch > newest_requested]
    upper_bound = min(newer_starts) if newer_starts else None
    return result, upper_bound


def resolve_patch(patch_starts, start_time, upper_bound=None):
    """Определяет патч матча по времени начала.

    Возвращает None, если матч старше самого старого из выбранных патчей или
    новее самого нового (start_time >= upper_bound — патч, который не собираем).
    """
    if upper_bound is not None and start_time >= upper_bound:
        return None
    for name, start in patch_starts:      # от нового патча к старому
        if start_time >= start:
            return name
    return None


def find_patch_boundary(session, headers, min_rank, max_rank, upper_bound,
                        delay=REQUEST_DELAY):
    """Бинарный поиск match_id, с которого начинается собираемый патч.

    upper_bound — start_time патча, который новее всех собираемых (например,
    7.42, когда собираем 7.41). /publicMatches отдаёт матчи от новых к старым,
    поэтому без этой функции пришлось бы постранично пролистать тысячи матчей
    нового патча, прежде чем дойти до нужного.

    Функция находит match_id самого свежего матча с start_time < upper_bound и
    возвращает его — это значение можно передать в less_than_match_id, чтобы
    сразу начать с нужного патча (курсор включает сам граничный матч, т.к.
    пагинация идёт строго по match_id < less_than_match_id).

    Возвращает None, если границы нет (все доступные матчи уже в нужном патче)
    или если определить её не удалось — тогда сбор идёт обычным образом.
    """
    params = {"min_rank": min_rank, "max_rank": max_rank}
    page, _err = api_get_json(session, PUBLIC_MATCHES_URL, params=params,
                              headers=headers)
    time.sleep(delay)
    if not page:
        return None
    newest = page[0]
    if (newest.get("start_time") or 0) < upper_bound:
        return None      # даже самый свежий матч уже в нужном патче

    high = newest.get("match_id") or 0      # заведомо новый патч
    low = 0
    for _ in range(64):                      # ~log2(10^10) шагов с запасом
        if high - low <= PAGE_SIZE:
            break
        mid = (low + high) // 2
        probe, _err = api_get_json(
            session, PUBLIC_MATCHES_URL,
            params={"min_rank": min_rank, "max_rank": max_rank,
                    "less_than_match_id": mid},
            headers=headers)
        time.sleep(delay)
        if not probe:
            low = mid            # страница пуста — граница ниже mid
            continue
        if (probe[0].get("start_time") or 0) >= upper_bound:
            high = mid           # вся страница ещё в новом патче
        elif (probe[-1].get("start_time") or 0) < upper_bound:
            low = mid            # вся страница уже в собираемом патче
        else:
            # граница внутри страницы: первый матч с start_time < upper_bound
            for match in probe:
                if (match.get("start_time") or 0) < upper_bound:
                    return match.get("match_id")
            return probe[-1].get("match_id")

    # линейный добой от high вниз до первого матча собираемого патча
    less_than = high
    for _ in range(200):
        probe, _err = api_get_json(
            session, PUBLIC_MATCHES_URL,
            params={"min_rank": min_rank, "max_rank": max_rank,
                    "less_than_match_id": less_than},
            headers=headers)
        time.sleep(delay)
        if not probe:
            return less_than
        for match in probe:
            if (match.get("start_time") or 0) < upper_bound:
                return match.get("match_id")
        less_than = probe[-1].get("match_id")
    return less_than


def hero_short_name(raw_name):
    """'npc_dota_hero_ancient_apparition' -> 'ancient_apparition'."""
    prefix = "npc_dota_hero_"
    if raw_name and raw_name.startswith(prefix):
        return raw_name[len(prefix):].lower()
    return (raw_name or "").lower().replace(" ", "_")


def load_heroes(session, headers):
    """id героя -> короткое имя (нижний регистр, через подчёркивание)."""
    data, err = api_get_json(session, HEROES_URL, headers=headers)
    if not isinstance(data, list):
        print(f"  ! не удалось получить /heroes ({err}) — оставляю hero_id")
        return {}
    return {h["id"]: hero_short_name(h.get("name") or h.get("localized_name"))
            for h in data if "id" in h}


class FatalApiError(RuntimeError):
    """API ответил ошибкой, которую ожиданием не исправить (400/401/403)."""


def is_fatal_error(err):
    """Ошибки, которые ожиданием не лечатся (неверный запрос или ключ)."""
    return any(err.startswith(f"HTTP {code}") for code in (400, 401, 403, 404))


def region_of(cluster):
    """Название региона по cluster матча или None, если кластер неизвестен."""
    if cluster is None:
        return None
    try:
        region_id = CLUSTER_REGION.get(int(cluster))
    except (TypeError, ValueError):
        return None
    return REGION_NAMES.get(region_id)


def match_invalid_reason(match, patch_starts, include_turbo, min_duration,
                         regions, allow_unknown_region=False,
                         ranked_only=True, upper_bound=None):
    """Локальные проверки валидности матча (без сетевых запросов).

    upper_bound — start_time патча, который новее всех собираемых: матчи с
    start_time >= upper_bound отбрасываются как «чужие» (новая версия игры).

    Возвращает (reason, region, patch):
        reason — None, если матч прошёл проверки, иначе короткая причина;
        region — регион матча (для валидных), patch — патч матча.
    """
    start_time = match.get("start_time") or 0
    patch = resolve_patch(patch_starts, start_time, upper_bound)
    if patch is None:
        if upper_bound is not None and start_time >= upper_bound:
            return "newer_patch", None, None   # патч новее собираемых (7.42)
        return "patch", None, None
    if not include_turbo and match.get("game_mode") == TURBO_GAME_MODE:
        return "turbo", None, None
    if ranked_only and match.get("lobby_type") != RANKED_LOBBY_TYPE:
        return "unranked", None, None    # только рейтинговые (lobby_type 7)

    radiant = match.get("radiant_team") or []
    dire = match.get("dire_team") or []
    if len(radiant) != 5 or len(dire) != 5:
        return "squad", None, None      # неполный состав (abandon/непарсеный матч)
    if any(not hero_id for hero_id in radiant + dire):
        # hero_id == 0: парсер OpenDota ещё не подтянул героев
        return "heroes", None, None

    if (match.get("duration") or 0) < min_duration:
        return "duration", None, None   # слишком короткий матч

    region = region_of(match.get("cluster"))
    if region is None:
        if not allow_unknown_region:
            return "unknown_region", None, None
        region = f"UNKNOWN_{match.get('cluster')}"
    elif region not in regions:
        return "foreign_region", None, None   # не Европа/СНГ

    return None, region, patch


def fetch_match_details(session, headers, match_id, timings):
    """Детали матча (GET /matches/<id>) с ожиданием восстановления API.

    Возвращает dict с деталями или None, если матча нет в OpenDota (404).
    Пока API недоступен (5xx, таймауты, 429), функция ждёт восстановления:
    пауза растёт от API_WAIT_BASE до API_WAIT_MAX.
    Суммарное время ожидания накапливается в timings["wait_sec"].

    FatalApiError — неверный запрос или ключ (400/401/403).
    """
    attempt = 0
    while True:
        attempt += 1
        data, err = api_get_json(session, f"{MATCH_URL}/{match_id}",
                                 headers=headers)
        if isinstance(data, dict):
            return data
        if err is None or err.startswith("HTTP 404"):
            return None                  # матча нет (удалён/приватный)
        if is_fatal_error(err):
            raise FatalApiError(err)
        wait = min(API_WAIT_MAX, API_WAIT_BASE * (2 ** (attempt - 1)))
        timings["wait_sec"] = timings.get("wait_sec", 0.0) + wait
        print(f"      ! API недоступен ({err}) — жду {wait:.0f} с, "
              f"всего ожидания {timings['wait_sec'] / 60:.1f} мин "
              f"(попытка {attempt})")
        time.sleep(wait)


def request_match_parse(session, headers, match_id):
    """Просит OpenDota поставить матч в очередь на разбор реплея.

    Возвращает True, если job принят (200/201/202), иначе False. Ошибки не
    фатальны: при лимите/недоступности просто пишем в лог. После разбора в
    матче появятся lane/lane_role и прочие поля парсера (подтянутся при
    повторном сборе).
    """
    try:
        resp = session.post(f"{REQUEST_PARSE_URL}/{match_id}",
                            headers=headers, timeout=REQUEST_TIMEOUT)
    except requests.RequestException as exc:
        print(f"      ! парсинг {match_id}: {type(exc).__name__}: {exc}")
        return False
    if resp.status_code in (200, 201, 202):
        return True
    if resp.status_code == 429:
        print(f"      ! парсинг {match_id}: 429 (лимит запросов парсинга)")
    return False


def details_invalid_reason(details, min_duration, regions,
                           allow_unknown_region=False):
    """Проверки валидности по деталям матча. Возвращает (reason, region)."""
    players = details.get("players") or []
    if len(players) != FULL_SQUAD:
        return "incomplete_players", None
    if any((p.get("leaver_status") or 0) >= LEAVER_ABANDON_THRESHOLD
           for p in players):
        return "leaver", None            # кто-то покинул игру

    if (details.get("duration") or 0) < min_duration:
        return "duration", None

    region = region_of(details.get("cluster"))
    if region is None:
        region_id = details.get("region")
        region = REGION_NAMES.get(region_id) if region_id else None
    if region is None:
        if not allow_unknown_region:
            return "unknown_region", None
        region = f"UNKNOWN_{details.get('cluster')}"
    elif region not in regions:
        return "foreign_region", None    # не Европа/СНГ

    return None, region


def extract_pick_order(details, hero_ids):
    """Порядок пиков героев из picks_bans (только реально сыгранные герои).

    OpenDota отдаёт picks_bans даже для нераспарсенных матчей (данные из GC),
    поэтому порядок пиков доступен без парсинга реплея. В список могут
    попадать герои, которых игрок выбрал, а затем сменил, — оставляем только
    героев, реально попавших в матч, сохраняя исходный порядок.
    """
    if not details:
        return []
    heroes = set(hero_ids)
    picks = [pb for pb in (details.get("picks_bans") or [])
             if pb.get("is_pick") and pb.get("hero_id") in heroes]
    picks.sort(key=lambda pb: pb.get("order", 0))
    seen, ordered = set(), []
    for pb in picks:
        hero_id = pb["hero_id"]
        if hero_id not in seen:      # на случай повторного выбора того же героя
            seen.add(hero_id)
            ordered.append(hero_id)
    return ordered


def extract_hero_stats(details):
    """hero_id -> dict со статистикой конца игры по полям STAT_FIELDS.

    Значения берутся из players[] ответа GET /matches/<id> и прогоняются через
    форматтер поля. lane/lane_role OpenDota заполняет только для полностью
    распарсенных по реплею матчей — для остальных значений нет (пусто). Все
    прочие поля (нетворс, крипы, урон, хил, KPM, золото, предметы, ранг,
    party_size, leaver_status, hero_variant, ability_upgrades_arr) есть и без
    разбора реплея.
    """
    stats = {}
    for player in (details or {}).get("players") or []:
        hero_id = player.get("hero_id")
        if not hero_id:
            continue
        entry = {}
        for suffix, key, formatter in STAT_FIELDS:
            entry[suffix] = formatter(player.get(key))
        stats[hero_id] = entry
    return stats


def stat_cell(stats, hero_id, suffix):
    """Значение статистики для колонки CSV (пустая строка, если нет данных)."""
    entry = stats.get(hero_id)
    if not entry:
        return ""
    value = entry.get(suffix)
    return "" if value is None else value


def build_row(match, details, radiant, dire, patch, hero_map, region,
              with_picks=True, stats=None):
    """Формирует строку CSV для одного матча.

    radiant/dire — hero_id по слотам (как в /publicMatches), details — ответ
    GET /matches/<id>. Точная длительность берётся из details (если есть).
    stats — заранее посчитанный extract_hero_stats(details) (иначе считается).
    """
    def hero(hero_id):
        return hero_map.get(hero_id, hero_id) if hero_map else hero_id

    duration = int((details or {}).get("duration")
                   or match.get("duration") or 0)
    row = (
        [match.get("match_id"), bool(match.get("radiant_win"))]
        + [hero(h) for h in radiant]
        + [hero(h) for h in dire]
        + [patch, duration, region]
    )

    if with_picks:
        picks = extract_pick_order(details, radiant + dire)
        row += [hero(h) for h in picks] + [""] * (PICK_COUNT - len(picks))

    if stats is None:
        stats = extract_hero_stats(details)
    for suffix, _, _ in STAT_FIELDS:      # статистика: сначала Radiant, потом Dire
        for team in (radiant, dire):
            row += [stat_cell(stats, h, suffix) for h in team] + [""] * (5 - len(team))

    return row


def collect_rank(session, headers, rank_name, min_rank, max_rank, target,
                 out_dir, patch_starts, hero_map, include_turbo, delay,
                 min_duration=MIN_DURATION_DEFAULT,
                 regions=VALID_REGIONS_DEFAULT,
                 allow_unknown_region=False, ranked_only=True,
                 with_picks=True, request_parse=False, fresh=False,
                 upper_bound=None, use_explorer=False):
    """Собирает `target` последних валидных матчей одного рейтинга в CSV.

    Прогресс хранится рядом с csv в <rank>.state.json: курсор пагинации
    (less_than_match_id), сколько матчей просмотрено (scanned) и записано
    (written). Повторный запуск продолжает с того же места и дописывает новые
    строки в конец csv. fresh=True — начать заново (старые файлы
    переименовываются в *.bak.<timestamp>).

    upper_bound — start_time патча новее всех собираемых; матчи с
    start_time >= upper_bound в csv не попадают (новая версия игры).

    use_explorer=True — страницы берутся через /api/explorer (SQL): в запрос
    сразу подставляются рейтинг, курсор match_id, окно патчей, Turbo,
    lobby_type, минимальная длительность и кластеры выбранных регионов.

    StateMismatch — сохранённое состояние не совместимо с текущим запуском.
    """
    path = os.path.join(out_dir, f"{rank_name}.csv")
    state_path = state_path_for(out_dir, rank_name)
    oldest_start = min(start for _, start in patch_starts)
    oldest_name = [n for n, s in patch_starts if s == oldest_start][0]
    fingerprint = config_fingerprint(
        min_rank, max_rank, [name for name, _ in patch_starts], include_turbo,
        min_duration, regions, allow_unknown_region, ranked_only, with_picks)

    if fresh:
        print(f"  режим --fresh: старые файлы {rank_name} переименовываются")
        backup_existing(path, state_path)

    state = load_state(state_path)
    csv_rows, header_ok, csv_ids = count_csv_rows(path, with_picks)
    fresh_file = not os.path.exists(path) or os.path.getsize(path) == 0

    seen = set(csv_ids)
    scanned = 0             # сколько матчей просмотрено с самого старта
    written = csv_rows      # сколько строк уже лежит в csv
    fetched = 0
    pages = 0
    patch_counts = Counter()
    region_counts = Counter()
    skip_counts = Counter()
    unknown_clusters = Counter()
    picks_ok = picks_bad = stats_ok = lanes_ok = 0
    parse_requested = parse_failed = 0
    timings = {"wait_sec": 0.0}
    less_than = None
    resumed = False
    created_at = None

    if state is not None:
        saved_written = state.get("written")
        saved_written = saved_written if isinstance(saved_written, int) else csv_rows
        problems = []
        if state.get("fingerprint") != fingerprint:
            problems.append("условия сбора (патчи/регионы/турбо/мин.длительность/"
                            "лобби/колонки/рейтинг) отличаются от сохранённых")
        if state.get("csv") != os.path.basename(path):
            problems.append(f"состояние относится к {state.get('csv')}")
        if csv_rows < saved_written:
            problems.append(f"в csv {csv_rows} строк, а в состоянии "
                            f"{saved_written} (файл обрезан?)")
        if problems:
            raise StateMismatch(
                f"{os.path.basename(state_path)}: " + "; ".join(problems)
                + ". Запустите с --fresh (старые файлы будут переименованы) "
                  "или укажите другую папку --out-dir")
        if csv_rows and not header_ok:
            raise StateMismatch(
                f"{os.path.basename(path)}: заголовок csv не совпадает с текущим "
                f"набором колонок (--no-picks?). Запустите с --fresh или "
                f"укажите другую папку --out-dir")
        resumed = True
        less_than = state.get("less_than")
        scanned = int(state.get("scanned") or 0)
        fetched = int(state.get("fetched") or 0)
        pages = int(state.get("pages") or 0)
        patch_counts = Counter(state.get("patch_counts") or {})
        region_counts = Counter(state.get("region_counts") or {})
        skip_counts = Counter(state.get("skip_counts") or {})
        unknown_clusters = Counter(state.get("unknown_clusters") or {})
        picks_ok = int(state.get("picks_ok") or 0)
        picks_bad = int(state.get("picks_bad") or 0)
        stats_ok = int(state.get("stats_ok") or 0)
        lanes_ok = int(state.get("lanes_ok") or 0)
        parse_requested = int(state.get("parse_requested") or 0)
        parse_failed = int(state.get("parse_failed") or 0)
        timings["wait_sec"] = float(state.get("wait_sec") or 0.0)
        created_at = state.get("created_at")
        if csv_rows > saved_written:
            print(f"  ! состояние отстало от csv ({saved_written} < {csv_rows} "
                  f"строк) — беру данные из csv")
    elif csv_rows:
        if not header_ok:
            raise StateMismatch(
                f"{os.path.basename(path)}: заголовок csv не совпадает с "
                f"текущим набором колонок (--no-picks?), а состояния нет — "
                f"не могу продолжить. Запустите с --fresh или укажите "
                f"другую папку --out-dir")
        print(f"  ! в {os.path.basename(path)} уже {csv_rows} строк, но "
              f"состояния нет — начну с последней страницы и пропущу "
              f"уже сохранённые матчи")

    state = {
        "version": STATE_VERSION,
        "rank": rank_name,
        "csv": os.path.basename(path),
        "target": target,
        "fingerprint": fingerprint,
        "created_at": created_at or datetime.now().isoformat(timespec="seconds"),
        "updated_at": None,
        "finished": None,
    }

    def persist(finished=None):
        """Сохраняет состояние на диск (вызывается после каждой страницы)."""
        state.update({
            "target": target,
            "less_than": less_than,
            "scanned": scanned,
            "written": written,
            "fetched": fetched,
            "pages": pages,
            "skip_counts": dict(skip_counts),
            "patch_counts": dict(patch_counts),
            "region_counts": dict(region_counts),
            "unknown_clusters": {str(k): v for k, v in unknown_clusters.items()},
            "picks_ok": picks_ok,
            "picks_bad": picks_bad,
            "stats_ok": stats_ok,
            "lanes_ok": lanes_ok,
            "parse_requested": parse_requested,
            "parse_failed": parse_failed,
            "wait_sec": timings["wait_sec"],
            "finished": finished,
        })
        try:
            save_state(state_path, state)
        except OSError as exc:
            print(f"  ! состояние {os.path.basename(state_path)} не сохранено: "
                  f"{exc}")

    print(f"\n=== {rank_name} (min_rank={min_rank}, max_rank={max_rank}) "
          f"-> {os.path.basename(path)} ===")
    if resumed:
        print(f"  ↺ продолжаю с {os.path.basename(state_path)}: в csv "
              f"{written} строк, просмотрено {scanned} матчей "
              f"(отброшено {max(0, scanned - written)}), "
              f"курсор less_than_match_id={less_than}")
    persist()

    if written >= target:
        print(f"  ✔ в csv уже {written} строк — цель {target} достигнута "
              f"(увеличьте --target, чтобы добрать ещё)")
        persist(finished="target")

    # Свежий старт при наличии верхней границы: пропускаем матчи более нового
    # патча (например, 7.42), чтобы не листать их тысячи страниц впустую.
    # Бинарный поиск по match_id сразу переводит курсор на начало нужного патча.
    if upper_bound is not None and less_than is None and written < target:
        if use_explorer:
            print("  окно патча учитывается в SQL (start_time < границы) — "
                  "бинарный поиск границы не нужен")
        else:
            print("  ищу начало собираемого патча (пропуск более новых матчей)...")
            boundary_id = find_patch_boundary(
                session, headers, min_rank, max_rank, upper_bound, delay)
            if boundary_id is not None:
                # less_than_match_id возвращает матчи строго с id < курсора,
                # поэтому +1, чтобы включить сам граничный матч нужного патча.
                less_than = boundary_id + 1
                print(f"  старт с match_id {boundary_id} "
                      f"(более новые матчи пропущены)")
            else:
                print("  граница не найдена — начинаю с последних матчей")

    written_at_start = written
    started = time.time()

    with open(path, "a", newline="", encoding="utf-8-sig") as fh:
        writer = csv.writer(fh)
        if fresh_file:
            writer.writerow(build_header(with_picks))
            fh.flush()

        try:
            while written < target:
                if use_explorer:
                    sql = build_explorer_sql(
                        min_rank, max_rank, less_than,
                        include_turbo=include_turbo,
                        min_duration=min_duration, regions=regions,
                        allow_unknown_region=allow_unknown_region,
                        ranked_only=ranked_only,
                        start_from=oldest_start, start_before=upper_bound)
                    if pages == 0:
                        print(f"  SQL: {sql}")
                    data, err = explorer_query(session, headers, sql)
                else:
                    params = {"min_rank": min_rank, "max_rank": max_rank}
                    if less_than is not None:
                        params["less_than_match_id"] = less_than

                    data, err = api_get_json(session, PUBLIC_MATCHES_URL,
                                             params=params, headers=headers)
                if data is None:
                    print(f"  ! страница не получена после {MAX_RETRIES} попыток "
                          f"({err}). Завершаю {rank_name}.")
                    persist(finished="page_error")
                    break
                if not data:
                    print("  матчи закончились (пустая страница)")
                    persist(finished="no_more_matches")
                    break

                pages += 1
                fetched += len(data)
                page_oldest = None
                new_ids = 0
                candidates = []      # матчи, прошедшие локальные проверки

                for match in data:
                    start_time = match.get("start_time") or 0
                    if page_oldest is None or start_time < page_oldest:
                        page_oldest = start_time

                    match_id = match.get("match_id")
                    if match_id is None or match_id in seen:
                        continue
                    seen.add(match_id)
                    new_ids += 1

                    reason, region, patch = match_invalid_reason(
                        match, patch_starts, include_turbo, min_duration,
                        regions, allow_unknown_region, ranked_only=ranked_only,
                        upper_bound=upper_bound)
                    if reason is not None:
                        skip_counts[reason] += 1
                        if reason == "unknown_region":
                            unknown_clusters[match.get("cluster")] += 1
                        continue
                    candidates.append((match, region, patch))
                scanned += new_ids

                # Детали матча: точная длительность, регион и leaver_status
                fatal = False
                for match, region, patch in candidates:
                    try:
                        details = fetch_match_details(
                            session, headers, match.get("match_id"), timings)
                    except FatalApiError as exc:
                        print(f"  ! детали матчей недоступны ({exc}) — "
                              f"завершаю {rank_name}; записанные строки "
                              f"сохранены")
                        fatal = True
                        break

                    if details is None:
                        skip_counts["no_details"] += 1
                    else:
                        reason, region = details_invalid_reason(
                            details, min_duration, regions,
                            allow_unknown_region)
                        if reason is not None:
                            skip_counts[reason] += 1
                        else:
                            radiant = match.get("radiant_team") or []
                            dire = match.get("dire_team") or []
                            stats = extract_hero_stats(details)
                            writer.writerow(build_row(
                                match, details, radiant, dire, patch,
                                hero_map, region, with_picks=with_picks,
                                stats=stats))
                            if with_picks:
                                picks = extract_pick_order(
                                    details, radiant + dire)
                                if len(picks) == PICK_COUNT:
                                    picks_ok += 1
                                else:
                                    picks_bad += 1
                            if stats:
                                stats_ok += 1
                            has_lane = any(s.get("lane") or s.get("lane_role")
                                           for s in stats.values())
                            if has_lane:
                                lanes_ok += 1
                            elif request_parse:
                                if request_match_parse(
                                        session, headers,
                                        match.get("match_id")):
                                    parse_requested += 1
                                else:
                                    parse_failed += 1
                                time.sleep(delay)
                            patch_counts[patch] += 1
                            region_counts[region] += 1
                            written += 1

                    if written >= target:
                        break
                    time.sleep(delay)    # rate limit на запрос деталей

                fh.flush()

                if fatal:
                    persist(finished="fatal_api_error")
                    break

                elapsed = time.time() - started
                session_written = written - written_at_start
                rate = (session_written / elapsed
                        if elapsed > 0 and session_written else 0)
                eta = (target - written) / rate if rate else 0
                wait_note = (f"  ожидание API={timings['wait_sec'] / 60:.1f} мин"
                             if timings["wait_sec"] else "")
                print(f"  стр.{pages:>4}  получено={fetched:>6}  "
                      f"просмотрено={scanned:>6}  "
                      f"записано={written:>6}/{target}"
                      f"  прошло={elapsed / 60:.1f} мин  "
                      f"осталось≈{eta / 60:.1f} мин" + wait_note)

                if written >= target:
                    print(f"  ✔ достигнут лимит {target} матчей")
                    persist(finished="target")
                    break

                if page_oldest is not None and page_oldest < oldest_start:
                    when = datetime.fromtimestamp(page_oldest).strftime(
                        "%Y-%m-%d %H:%M")
                    print(f"  ✔ дошли до начала патча {oldest_name} ({when}) — "
                          f"более старые данные не нужны")
                    persist(finished="patch_boundary")
                    break

                page_last_id = data[-1].get("match_id")
                if page_last_id is None or (less_than is not None
                                            and page_last_id >= less_than):
                    print("  ! пагинация не продвигается — останавливаюсь")
                    persist(finished="pagination_stuck")
                    break

                less_than = page_last_id      # курсор следующей страницы
                persist()
                time.sleep(delay)
        except KeyboardInterrupt:
            fh.flush()
            persist(finished="interrupted")
            raise
        except BaseException:
            fh.flush()
            persist(finished="error")
            raise

    if state.get("finished") is None:
        persist(finished="stopped")

    print(f"  {os.path.basename(path)}: {written} строк "
          f"(до запуска было {csv_rows}); просмотрено {scanned} матчей, "
          f"отброшено {max(0, scanned - written)}")
    print(f"  по патчам: {dict(sorted(patch_counts.items()))}")
    if region_counts:
        print(f"  регионы: {dict(sorted(region_counts.items()))}")
    if with_picks:
        print(f"  порядок пиков: полный {picks_ok}, неполный {picks_bad}")
    print(f"  со статистикой героев: {stats_ok} матчей; "
          f"с lane/lane_role (разбор реплея): {lanes_ok}")
    if request_parse:
        print(f"  запрошен парсинг OpenDota: {parse_requested} "
              f"(не принято: {parse_failed})")
    if skip_counts:
        print(f"  отброшено: {dict(sorted(skip_counts.items()))}")
    if unknown_clusters:
        top = sorted(unknown_clusters.items(), key=lambda kv: -kv[1])
        print(f"  неизвестные кластеры: {dict(top)}")
    if timings["wait_sec"]:
        print(f"  ожидание восстановления API: "
              f"{timings['wait_sec'] / 60:.1f} мин")
    print(f"  состояние сохранено: {os.path.basename(state_path)} "
          f"(finished={state.get('finished')})")
    return written, fetched, pages, path, patch_counts, skip_counts


def parse_args(argv=None):
    parser = argparse.ArgumentParser(
        description="Выгрузка последних матчей по рейтингам Dota 2 в CSV (OpenDota)")
    parser.add_argument("--target", type=int, default=TARGET_DEFAULT,
                        help="сколько матчей собирать на каждый рейтинг "
                             "(по умолчанию %(default)s)")
    parser.add_argument("--ranks", nargs="+", default=RANK_NAMES,
                        choices=RANK_NAMES,
                        help="какие рейтинги собирать (по умолчанию все)")
    parser.add_argument("--out-dir", default=os.path.dirname(os.path.abspath(__file__)),
                        help="папка для csv-файлов (по умолчанию — папка скрипта)")
    parser.add_argument("--patches", nargs="+", default=list(PATCH_NAMES_DEFAULT),
                        help="патчи, матчи которых сохраняем (по умолчанию 7.41 7.40)")
    parser.add_argument("--delay", type=float, default=REQUEST_DELAY,
                        help="пауза между запросами, сек (по умолчанию %(default)s)")
    parser.add_argument("--include-turbo", action="store_true",
                        help="не отфильтровывать Turbo (game_mode 23)")
    parser.add_argument("--min-duration", type=int, default=MIN_DURATION_DEFAULT,
                        help="минимальная длительность матча в секундах "
                             "(по умолчанию %(default)s = 20 минут)")
    parser.add_argument("--regions", nargs="+", default=list(VALID_REGIONS_DEFAULT),
                        help="валидные регионы (по умолчанию: %(default)s); "
                             f"доступны: {', '.join(sorted(REGION_NAMES.values()))}")
    parser.add_argument("--allow-unknown-region", action="store_true",
                        help="не отбрасывать матчи с неизвестным кластером "
                             "(region = UNKNOWN_<cluster>); для отладки")
    parser.add_argument("--include-unranked", action="store_true",
                        help="не отбрасывать нерейтинговые лобби "
                             "(по умолчанию только lobby_type 7 = Ranked)")
    parser.add_argument("--no-picks", action="store_true",
                        help="не добавлять колонки pick_1..pick_10 "
                             "(порядок пиков героев)")
    parser.add_argument("--request-parse", action="store_true",
                        help="для матчей без lane/lane_role просить OpenDota "
                             "распарсить реплей (POST /request/<id>); парсинг "
                             "асинхронный — данные появятся при повторном сборе")
    parser.add_argument("--fresh", action="store_true",
                        help="начать сбор заново: старые <rank>.csv и "
                             "<rank>.state.json переименовываются в "
                             "*.bak.<timestamp> (по умолчанию сбор "
                             "продолжается с сохранённого состояния)")
    parser.add_argument("--explorer", action="store_true",
                        help="брать страницы матчей через /api/explorer (SQL) "
                             "вместо /api/publicMatches; условия отбора "
                             "подставляются в SQL-запрос")
    parser.add_argument("--api-key", default=os.environ.get("OPENDOTA_API_KEY", ""),
                        help="API-ключ OpenDota (или переменная окружения "
                             "OPENDOTA_API_KEY)")
    return parser.parse_args(argv)


def main(argv=None):
    args = parse_args(argv)
    try:  # прогресс должен быть виден сразу, даже при выводе в файл
        sys.stdout.reconfigure(line_buffering=True)
    except (AttributeError, ValueError):
        pass
    out_dir = os.path.abspath(args.out_dir)
    os.makedirs(out_dir, exist_ok=True)

    session = requests.Session()
    headers = {}
    if args.api_key:
        headers["Authorization"] = f"Bearer {args.api_key}"

    regions = [r.strip().upper() for r in args.regions]
    known_regions = {name.upper() for name in REGION_NAMES.values()}
    unknown = [r for r in regions if r not in known_regions]
    if unknown:
        print(f"✗ Неизвестные регионы: {', '.join(unknown)}")
        print(f"  доступны: {', '.join(sorted(known_regions))}")
        return 2

    print("=" * 72)
    print("OpenDota: выгрузка последних матчей по рейтингам")
    print(f"  источник : "
          + ("/api/explorer (SQL по public_matches) — --explorer"
             if args.explorer else "/api/publicMatches"))
    print(f"  рейтинги : {', '.join(args.ranks)}")
    print(f"  цель     : {args.target} матчей на рейтинг")
    print(f"  патчи    : {', '.join(args.patches)}")
    print(f"  Turbo    : {'включён' if args.include_turbo else 'исключён (game_mode 23)'}")
    print("  герои    : имена (например, ancient_apparition)")
    print(f"  регионы  : {', '.join(regions)}"
          + (", неизвестные кластеры тоже" if args.allow_unknown_region else ""))
    print(f"  мин.длит.: {args.min_duration} с ({args.min_duration / 60:.0f} мин), "
          f"без ливеров (leaver_status < {LEAVER_ABANDON_THRESHOLD})")
    print(f"  лобби    : "
          + ("любые" if args.include_unranked
             else f"только рейтинговые (lobby_type {RANKED_LOBBY_TYPE})"))
    print(f"  пики     : "
          + ("выключены" if args.no_picks
             else "pick_1..pick_10 (порядок пиков из picks_bans)"))
    print("  статистика: lane, lane_role, networth, creeps, damage_to_hero, "
          "damage_to_building, heal, kills_per_min, gold_spent, actions_per_min, "
          "hero_variant, rank_tier, party_size, leaver_status, is_radiant, "
          "item_0..item_5, item_neutral, ability_upgrades_arr")
    print("  парсинг  : "
          + ("запрашивается для матчей без lane/lane_role"
             if args.request_parse else "не запрашивается (--request-parse)"))
    print(f"  папка    : {out_dir}")
    print(f"  задержка : {args.delay} с/запрос")
    print("=" * 72)

    patch_starts, upper_bound = fetch_patch_starts(session, headers, args.patches)
    if not patch_starts:
        print("✗ Не удалось определить патчи. Завершаю.")
        return 1
    print("Патчи (начало по start_time):")
    for name, start in patch_starts:
        print(f"  {name}: {datetime.fromtimestamp(start):%Y-%m-%d %H:%M:%S} "
              f"(epoch {start})")
    if upper_bound is not None:
        print(f"  верхняя граница: "
              f"{datetime.fromtimestamp(upper_bound):%Y-%m-%d %H:%M:%S} "
              f"(epoch {upper_bound}) — матчи новее отбрасываются")

    print("Загружаю список героев...")
    hero_map = load_heroes(session, headers)
    print(f"  получено героев: {len(hero_map)}")
    time.sleep(args.delay)

    rank_lookup = {r[0]: (r[1], r[2]) for r in RANKS}
    summary = []
    started = time.time()

    for rank_name in args.ranks:
        min_rank, max_rank = rank_lookup[rank_name]
        try:
            written, fetched, pages, path, patch_counts, skip_counts = collect_rank(
                session, headers, rank_name, min_rank, max_rank, args.target,
                out_dir, patch_starts, hero_map, args.include_turbo, args.delay,
                min_duration=args.min_duration, regions=regions,
                allow_unknown_region=args.allow_unknown_region,
                ranked_only=not args.include_unranked,
                with_picks=not args.no_picks,
                request_parse=args.request_parse, fresh=args.fresh,
                upper_bound=upper_bound, use_explorer=args.explorer)
            summary.append((rank_name, written, fetched, pages, path,
                            patch_counts, skip_counts))
        except StateMismatch as exc:
            print(f"  ✗ {rank_name}: {exc}")
            summary.append((rank_name,) + (None,) * 6)
        except KeyboardInterrupt:
            print("\n⏸ Прервано пользователем — записанные строки уже сохранены.")
            break
        except Exception as exc:  # noqa: BLE001 — скрипт не должен падать целиком
            print(f"  ! Непредвиденная ошибка для {rank_name}: "
                  f"{type(exc).__name__}: {exc}")
            summary.append((rank_name,) + (None,) * 6)
        time.sleep(args.delay)

    print("\n" + "=" * 72)
    print("ИТОГО")
    print(f"  всего времени: {(time.time() - started) / 60:.1f} мин")
    for rank_name, written, fetched, pages, path, patch_counts, skip_counts in summary:
        if written is None:
            print(f"  {rank_name:<9} ОШИБКА")
        else:
            print(f"  {rank_name:<9} {written:>6} строк  "
                  f"({fetched} получено, {pages} страниц) -> "
                  f"{os.path.basename(path)}  патчи: "
                  f"{dict(sorted(patch_counts.items()))}")
            if skip_counts:
                print(f"  {'':<9} отброшено: {dict(sorted(skip_counts.items()))}")
    print("=" * 72)
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except KeyboardInterrupt:
        print("\nПрервано пользователем.")
        sys.exit(130)
