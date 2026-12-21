# 🌊 HB Surf Calendar

A daily surf note for Huntington Beach Pier that shows up in your iPhone or Google calendar and keeps itself updated.

| | Means |
|---|---|
| 🟠 **Best** | 4ft+ with good morning wind **and** a combo swell |
| 🟢 **Good** | 4ft+ with offshore or glassy wind in the morning |
| ⚪ | Everything else (size shown, plus "Poor" if it's big but the wind is bad) |

Example: `🟢 4–6ft Good · clean 5am–10am`. Tap the event to see swells, wind and a Surfline link.

- **Days 1–6:** Surfline's forecast for HB Pier Southside (the same numbers as the app)
- **Days 7–16:** rougher Open-Meteo outlook, marked with `~`
- **Past days** stay on the calendar so the month stays filled in, like the whiteboard

## One-time setup (about 10 minutes, free)

1. **Make a GitHub account** at github.com if you don't have one.
2. **Create a new repository**, for example `surf-cal`. It must be **Public**, because free GitHub Pages requires that.
3. **Upload these files.** Open the repo, choose **Add file → Upload files**, and drag in everything from this folder. Keep the folder structure; the `.github` folder matters. If your computer hides it, use GitHub Desktop or create `.github/workflows/update.yml` with **Add file → Create new file** and paste the contents in.
4. **Let the bot save updates.** Go to **Settings → Actions → General → Workflow permissions**, choose **Read and write**, and save.
5. **Turn on the website.** Go to **Settings → Pages**, set the source to **Deploy from a branch**, then choose branch `main` and folder `/docs`, and save.
6. **Run it once.** Go to **Actions → Update surf calendar → Run workflow**. After that it runs every 3 hours by itself.
7. **Open** `https://YOUR-USERNAME.github.io/surf-cal/` on your phone and tap **Add to iPhone Calendar**. Send that same link to your friends.

## Optional: use your Surfline Premium login (16 days instead of 6)

Do this on a computer, in Chrome:

1. Log in at surfline.com.
2. Right-click the page, choose **Inspect**, open the **Application** tab, then **Cookies** → `https://www.surfline.com`.
3. Find the cookie called **`access_token`** and copy its value, the long string of letters and numbers.
4. In your GitHub repo, go to **Settings → Secrets and variables → Actions → New repository secret**. Name it `SURFLINE_TOKEN` and paste the value.
5. Go to **Actions → Run workflow**. The run log should say `Surfline with your login: 16 days`.

The token is stored as a GitHub secret, so it never shows up in the public files or the calendar.

**When it expires,** which happens every so often, the calendar keeps working on the free 6 days plus the outlook. It also puts a `🔑 Surfline login expired` note on today so you know to repeat steps 1–4.

**Heads up:**
- Never paste your Surfline password anywhere in this repo. Only the token goes in, and only as a secret.
- Automated use of a Premium account may break Surfline's terms, and the worst case is your account getting flagged. Checking every 3 hours is light, but if you'd rather be extra careful, change the schedule in `update.yml` to every 6 hours (`17 */6 * * *`).
- The calendar link is public, so anyone you share it with sees your Premium-length forecast.

## Tweaking

The settings are at the top of `surfcal.py`:
- `MIN_GOOD_FT`: the size that counts as good (4)
- `WINDOW_START_HOUR` / `WINDOW_END_HOUR`: the hours that matter (5am–11am)
- `LIGHT_WIND_MPH`: wind at or under this counts as good from any direction (6)
- `COMBO_*`: how big and how different two swells need to be to count as a combo
- `SURFLINE_SPOT_ID`: swap in another spot. It's the long code at the end of a Surfline spot URL.

## Notes
- **iPhone:** to set how often it refreshes, go to Settings → Calendar → Accounts → Fetch New Data.
- **Google** refreshes subscribed calendars on its own schedule, sometimes only every 12–24 hours.
- Surfline doesn't offer an official API. This uses the same public data the website loads, so it's for personal and friends use only. If Surfline changes something, the calendar automatically falls back to Open-Meteo.
