import requests, math
from math import isfinite


def get_transit_status(delay_minutes: float | None = None) -> dict[str, float | str | None]:
    """Normalize a delay supplied by a configured transit provider or the user."""
    if delay_minutes is None:
        return {
            "delay_minutes": None,
            "source": "unavailable",
            "status": "No transit delay feed is configured."
        }
    delay = float(delay_minutes)
    if not isfinite(delay):
        raise ValueError("Transit delay must be a finite number.")
    delay = max(0.0, delay)
    return {
        "delay_minutes": delay,
        "source": "reported",
        "status": f"Reported delay: {delay:g} minutes."
    }


def fetch(url, params):
    r=requests.get(url,params=params,timeout=35); r.raise_for_status(); return r.json()

def cities(name):
    return [p for p in fetch('https://geocoding-api.open-meteo.com/v1/search',{'name':name,'count':30,'countryCode':'IN','language':'en'}).get('results',[]) if p.get('country_code')=='IN']

def weather(lat,lon):
    return fetch('https://api.open-meteo.com/v1/forecast',{'latitude':lat,'longitude':lon,'current':'temperature_2m,relative_humidity_2m,wind_speed_10m','daily':'temperature_2m_max,temperature_2m_min,precipitation_probability_max','timezone':'auto','forecast_days':7})

def nearby(lat,lon,kind,radius=10000):
    tags={'Heritage':['[historic]','[tourism=museum]','[tourism=attraction]','[amenity=place_of_worship]'],'Hotels':['[tourism=hotel]','[tourism=guest_house]'],'Food':['[amenity=restaurant]','[amenity=cafe]']}[kind]
    q='[out:json][timeout:25];('+''.join(f'nwr{tag}(around:{int(radius)},{float(lat)},{float(lon)});' for tag in tags)+');out center 150;'
    last=None
    for endpoint in ['https://overpass-api.de/api/interpreter','https://overpass.kumi.systems/api/interpreter']:
        try:
            data=fetch(endpoint,{'data':q}); result=[]
            for e in data.get('elements',[]):
                t=e.get('tags',{}); c=e.get('center',e)
                if not t.get('name') or 'lat' not in c: continue
                a,b=c['lat'],c['lon']; h=math.sin(math.radians(a-lat)/2)**2+math.cos(math.radians(lat))*math.cos(math.radians(a))*math.sin(math.radians(b-lon)/2)**2
                result.append({'name':t['name'],'latitude':a,'longitude':b,'distance_km':round(6371*2*math.asin(min(1,math.sqrt(h))),2),'opening_hours':t.get('opening_hours','Unknown'),'osm':f"https://www.openstreetmap.org/{e['type']}/{e['id']}"})
            return sorted(result,key=lambda x:x['distance_km'])
        except requests.RequestException as e: last=e
    raise RuntimeError('Map service unavailable; try again later.') from last
