import sys, os, shutil, urllib.error, importlib
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from datetime import datetime, timedelta

def run(mode):
    os.environ["SURFLINE_TOKEN"] = "abc123"
    import surfcal; importlib.reload(surfcal)
    surfcal.OUT_DIR = f"/tmp/surfcal_{mode}"; shutil.rmtree(surfcal.OUT_DIR, ignore_errors=True)
    start = datetime.now(surfcal.TZ).replace(hour=0, minute=0, second=0, microsecond=0)
    def wave_wind(days):
        wave, wind = [], []
        for i in range(days):
            for h in range(24):
                ts = int((start + timedelta(days=i, hours=h)).timestamp())
                wave.append({"timestamp": ts, "surf": {"min": 4, "max": 5 if i % 2 else 3},
                             "swells": [{"height": 3, "period": 14, "direction": 280}]})
                wind.append({"timestamp": ts, "speed": 3, "direction": 40, "directionType": "Offshore"})
        return ({"associated": {"units": {"waveHeight": "FT"}}, "data": {"wave": wave}},
                {"associated": {"units": {"windSpeed": "KTS"}}, "data": {"wind": wind}})
    calls = []
    def fake(url, tries=3):
        calls.append(url)
        if "services.surfline" in url:
            tok = "accessToken" in url
            if tok and mode == "expired":
                raise urllib.error.HTTPError(url, 401, "no", {}, None)
            W, N = wave_wind(16 if tok else 6)
            return W if "/wave" in url else N
        raise RuntimeError("offline")  # Open-Meteo off for this test
    surfcal.get_json = fake
    surfcal.main()
    assert "abc123" not in open(f"{surfcal.OUT_DIR}/surf.ics").read(), "token leaked!"
    print(f"[{mode}] token problem:", surfcal.TOKEN_PROBLEM, "\n")

run("ok"); run("expired")
