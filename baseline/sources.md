# Данные и метод

В [репозитории команды](https://github.com/AdetyTy/DotaDraftPredictor/tree/6ee3c549748436a5726704a0e466fac8ea972c69) взяли `filtered_matches.parquet` с 160 000 матчей. В нём не было времени начала. Чтобы разделить матчи по датам, нашли эти же игры по `match_id` в двух источниках.

| Источник | Совпало матчей | Период |
|---|---:|---|
| [Kaggle, dota2.csv](https://www.kaggle.com/datasets/amdy0k/dota2-1million-rankedallpick-matches) | 139 665 | 13–23 сентября 2026 |
| [OpenDota Explorer](https://www.opendota.com/explorer) | 20 335 | 4–5 ноября 2026 |

В `matches_checked.parquet` сохранили те же ID, команды и результаты. Для сверки имён с ID героев использовали `hero_stats.parquet`. Номер столбца героя обозначает место в таблице. Порядок пиков неизвестен.

Из источников взяли время начала, длительность, режим, тип лобби и средний ранг. Исходная длительность осталась в `duration_file`, уточнённая записана в `duration`. Даты сверили с [границами патчей OpenDota](https://api.opendota.com/api/constants/patch).

В расчёт вошли сентябрьские матчи. В ноябре почти все игры помечены как Immortal, при этом встречается код 75, который [скрипт команды](https://github.com/AdetyTy/DotaDraftPredictor/blob/6ee3c549748436a5726704a0e466fac8ea972c69/fetch_matches.py#L248-L258) относит к Divine.

Два способа учесть сторону каждого героя описаны в [работе Semenov и соавторов](https://doi.org/10.1007/978-3-319-52920-2_3).

## Запросы для ноябрьских матчей

Из двух ответов OpenDota оставили только ID из таблицы команды. Для запуска ноутбука повторять запросы не нужно.

```sql
SELECT match_id, start_time, duration, game_mode, lobby_type, avg_rank_tier,
       radiant_win, radiant_team, dire_team
FROM public_matches
WHERE match_id BETWEEN 9075881117 AND 9076938975 AND avg_rank_tier >= 75
ORDER BY match_id DESC LIMIT 20000
```

```sql
SELECT match_id, start_time, duration, game_mode, lobby_type, avg_rank_tier,
       radiant_win, radiant_team, dire_team
FROM public_matches
WHERE (match_id BETWEEN 9075881117 AND 9075954284 AND avg_rank_tier >= 75)
   OR (match_id BETWEEN 9075682127 AND 9075750812 AND avg_rank_tier BETWEEN 10 AND 15)
ORDER BY match_id DESC LIMIT 20000
```

## Версии при проверке

Python 3.14.7, numpy 2.5.5, pandas 3.1.2, scipy 1.18.1, scikit-learn 1.10.0, pyarrow 26.0.1, matplotlib 3.11.2.
