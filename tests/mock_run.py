import sys, os, json, shutil
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import surfcal
from datetime import datetime, timedelta, timezone

surfcal.OUT_DIR = "/tmp/surfcal_test"
shutil.rmtree(surfcal.OUT_DIR, ignore_errors=True)
TZ = surfcal.TZ
start = datetime.now(TZ).replace(hour=0, minute=0, second=0, microsecond=0)

# scenario per day: (surf min, max, swells, wind mph, wind type)
scen = [
  (4,5,[(3.0,15,275),(2.0,16,200)], 3,"Offshore"),     # combo + glassy -> BEST
  (4,6,[(4.0,14,280)],              5,"Offshore"),     # GOOD
  (4,6,[(4.0,13,280)],             14,"Onshore"),      # poor wind
  (2,3,[(2.0,12,270)],              2,"Offshore"),     # small
  (1,2,[(1.0,9,260)],               8,"Cross-shore"),
  (4,5,[(2.5,17,195),(2.0,13,285)], 4,"Offshore"),     # BEST
]
wave, wind = [], []
for i,(lo,hi,sw,ws,wt) in enumerate(scen):
    for h in range(24):
        ts = int((start + timedelta(days=i, hours=h)).timestamp())
        wave.append({"timestamp":ts,"utcOffset":-8,"surf":{"min":lo,"max":hi,"plus":False,"humanRelation":"Chest to head"},
                     "swells":[{"height":a,"period":b,"direction":c} for a,b,c in sw]+[{"height":0,"period":0,"direction":0}]})
        wind.append({"timestamp":ts,"speed":ws/1.15078,"direction":40 if wt=="Offshore" else 250,"directionType":wt})
W = {"associated":{"units":{"waveHeight":"FT","swellHeight":"FT"}},"data":{"wave":wave}}
N = {"associated":{"units":{"windSpeed":"KTS"}},"data":{"wind":wind}}

times=[]; hs=[];ps=[];ds=[];h2=[];p2=[];d2=[]; wsp=[]; wdir=[]
for i in range(16):
    for h in range(24):
        t=(start+timedelta(days=i,hours=h)); times.append(t.strftime("%Y-%m-%dT%H:%M"))
        hs.append(3.5 if i%3==0 else 2.0); ps.append(15); ds.append(270)
        h2.append(2.0 if i%3==0 else None); p2.append(14 if i%3==0 else None); d2.append(190 if i%3==0 else None)
        wsp.append(3.0 if i%2==0 else 12.0); wdir.append(45 if i%2==0 else 260)
M = {"hourly":{"time":times,"swell_wave_height":hs,"swell_wave_period":ps,"swell_wave_direction":ds,
     "secondary_swell_wave_height":h2,"secondary_swell_wave_period":p2,"secondary_swell_wave_direction":d2,"wave_height":hs}}
X = {"hourly":{"time":times,"wind_speed_10m":wsp,"wind_direction_10m":wdir}}

def fake(url, tries=3):
    if "forecasts/wave" in url: return W
    if "forecasts/wind" in url: return N
    if "marine-api" in url: return M
    if "api.open-meteo" in url: return X
    raise RuntimeError(url)
surfcal.get_json = fake
surfcal.main()
