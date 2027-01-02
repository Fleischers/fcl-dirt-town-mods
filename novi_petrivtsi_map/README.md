# Нові Петрівці (Яр та Київське море) — Кастомна мапа для Dirt Town

Кастомний сайт масштабу **1:1 (`1024 × 1024 м`, сітка `4096 × 4096` @ `0.25 м`)** для **Dirt Town (v0.2.0)** за мотивами реального ландшафту с. Нові Петрівці (Вишгородський р-н, Київська обл.): верхнє плато з вул. Святослава князя та музеєм «Хутір Савки», глибокий яр зі ставком, серпантин до узбережжя Київського водосховища, кручі **Ново-Петрівського геологічного розрізу**, Дикий пляж і два кам'яні хвилерізи.

Детальна документація формату сайту та таблиця координат: [`FORMAT.md`](FORMAT.md) · Ідеї та дорожня карта: [`NOTES.md`](NOTES.md).

---

## Швидке встановлення (Локальний тест прототипу)

Скопіюйте згенеровану папку `novi_petrivtsi_map/site/novi_petrivtsi` у локальну директорію сайтів **Dirt Town**:

```powershell
Copy-Item -Recurse -Force novi_petrivtsi_map\site\novi_petrivtsi "$env:APPDATA\Dirt Town\<SteamAccountID>\sites\novi_petrivtsi"
```

Запустіть **Dirt Town** → відкрийте сайт `novi_petrivtsi` у грі або у вбудованому **Site Editor**. На верхньому плато біля вул. Святослава князя спавняться пікап із причепленою **Forward Station** (`forward_station = "hitched"`), бульдозер `dozer` та навантажувач `large_loader`.

---

## Пайплайн генерації та оновлення реальними геоданими (`tools/`)

Пайплайн працює на чистому **Python 3.11+ із Pillow** (без додаткових залежностей):

1. **Перевірка Bounding Box (`1024 × 1024 м`) і координат усіх 11 орієнтирів:**
   ```powershell
   python novi_petrivtsi_map/tools/bbox.py
   ```
2. **Завантаження реальних геоданих з інтернету (OSM Overpass API + висоти AWS Terrarium `z=15`):**
   ```powershell
   python novi_petrivtsi_map/tools/fetch_geodata.py
   ```
   *Опціонально — підключення локального FABDEM / Copernicus GLO-30 (`.asc` / `.hgt` / `.png`) або OpenTopography API:*
   ```powershell
   python novi_petrivtsi_map/tools/fetch_geodata.py --dem-file path\to\fabdem_clip.asc
   python novi_petrivtsi_map/tools/fetch_geodata.py --opentopo-key <API_KEY>
   ```
3. **Збірка ігрового пакету сайту в `site/novi_petrivtsi/`:**
   ```powershell
   python novi_petrivtsi_map/tools/build_site.py
   ```
   *(Якщо `data/` ще не завантажено, автоматично генерується калібрований топографічний прототип; якщо потрібен мінімальний `.toml` строго з ключами `reference/test_site`, додайте `--profile minimal`).*
4. **Валідація TOML, 16-бітного PNG, ліміту матеріалів (`≤ 16`) і розміру для коопу (`< 16 МБ`):**
   ```powershell
   python novi_petrivtsi_map/tools/validate_site.py
   ```
