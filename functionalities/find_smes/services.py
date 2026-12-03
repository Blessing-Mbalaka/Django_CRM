"""Native Django port of supplied SME Explorer routes; map and routing behaviour retained.
CSV persistence is replaced by company-scoped database queries. Provider credentials
use the existing encrypted company-integration settings.
"""
from django.http import JsonResponse, HttpResponse
from .directory import rows
from .providers import setting, token

def jsonify(*args, **kwargs):
    return JsonResponse(args[0] if args else kwargs, safe=False)

import csv, io, os, math, re, threading, time
from pathlib import Path
import requests
FIELDS = ['name', 'coordinates', 'location', 'precision', 'match_distance_m', 'province', 'service']
MAX_SMES = 20000
PROVINCES = {'ec': 'Eastern Cape', 'fs': 'Free State', 'gp': 'Gauteng', 'kzn': 'KwaZulu-Natal', 'zn': 'KwaZulu-Natal', 'lp': 'Limpopo', 'mp': 'Mpumalanga', 'nc': 'Northern Cape', 'nw': 'North West', 'wc': 'Western Cape'}
SERVICE_RULES = [('Clothing & Retail', "pick ?n'? ?pay clothing|ok furniture"), ('Education & Childcare', 'kleuterskool|klueterskool|dagsorg|pre-?school|pre-?primary|creche|crèche|daycare|day care|driving school'), ('Pets & Veterinary', 'veterin|doggie|\\bvets?\\b|vetshop|animal (hospital|clinic)|\\bpets?\\b|pet ?shop|kennels?|cattery|aquarium'), ('Beauty & Wellness', '\\bsalon|hair|barber|beauty|\\bnails?\\b|naelsalon|haarsalon|massage|day ?spa|(?<!hotel & )(?<!hotel and )(?<!guesthouse and )\\bspa\\b(?!r)|tattoo|cosmetic|\\blash(es)?\\b|\\bbrows?\\b|make-?up|waxing|wellness cent'), ('Accommodation', 'hotel|lodge|guest ?house|guestroom|guesthouse|gastehuis|gastehuys|gasteplaas|\\bb ?& ?b\\b|\\bbnb\\b|bed (and|&) breakfast|\\binns?\\b|resort|\\bcamp(?!us)|bush ?[cb]amp|kampeer|chalets?\\b|cottages?\\b|self[- ]?catering|selfsorg|backpacker|hostel|accom+odation|akkommodasie|\\bmanor\\b|tented|caravan|holiday|vakansie|guest ?farm|\\bsuites?\\b|apartments?\\b|retreat|rondavel|overnight|bungalow|\\bkamers\\b|\\bhuts\\b|\\bcabins?\\b|glamping|getaway|hideaway|\\bpalace\\b|\\boord\\b|\\bguest|lapa\\b|airbnb|game farm|bush ?villa|safari lodge'), ('Bars & Liquor', "(?<!coffee )\\bbars?\\b|\\bpubs?\\b|tavern|liquor|bottle ?store|drankwinkel|drank\\b|brewery|brewing|brewer'?s?\\b(?! bbq)|\\bbrew\\b|shebeen|\\blounge\\b|wine ?(bar|shop|cellar)|wynkelder|distill|tap ?room|\\bales?\\b|\\bbeer|cocktail|\\bspirits\\b|night ?club|jazz club|\\bsaloon|norman goodfellow|cellarbrations|cellars\\b|\\bwines\\b|\\barms\\b|brauhaus|drakwinkl|\\bboba\\b"), ('Restaurants & Takeaways', "restaurant|restaurante|eatery|eethuis|bistro|\\bcaf[eéè]|cafe\\b|\\bcaff|kafee|\\bkaf[eé]e?\\b|koffie|coffee|pizza|pizzeria|\\bgrill|kitchen|chicken|burger|sushi|steak|\\bspur\\b|nando|\\bkfc\\b|wimpy|mugg ?& ?bean|ocean basket|debonair|steers|romans|fishaways|\\bpies?\\b|chips|\\bfish\\b|\\bdeli\\b|bakery|bakkery|roadhouse|take ?aways?|takeout|\\bfood\\b|diner\\b|\\bdros\\b|panarott|john dory|mcdonald|burger king|chesa ?nyama|shisa ?nyama|braai|\\bkota|curr(y|ies)|tea ?(room|garden|house)|ice ?cream|gelato|do(ugh)?nuts?|krispy|waffle|pancake|biltong|tuck ?shop|tuckshop|cuisine|trattoria|ristorante|osteria|cantina|tacos?\\b|shawarma|kebab|souvlaki|noodle|ramen|\\bthai\\b|chinese|indian|\\bwok\\b|dim ?sum|vetkoek|fat ?cakes?|padstal|farm ?stall|farmstall|plaaswinkel|\\beats?\\b|dining|brasserie|catering|juice|smoothie|milkshake|milky lane|kauai|cinnabon|barcelos|galito|chicken licken|hungry lion|king pie|pie city|col'?cacchio|mo?chachos|rocomamas|tashas|vida e|seattle coffee|starbucks|bootlegger|sakhumzi|killer prawns|\\bprawns?\\b|\\bbbq\\b|boerewors|sandwich|canteen|\\bchef\\b|pasta|tapas|mexican|greek|portuguese|italian|oriental|\\basian\\b|buffet|snacks?\\b|\\bfries\\b|\\bgrub\\b|\\byum\\b|scooters pizza|\\bscooters\\b|panini|bagel|\\bbake|cake|patisserie|confection|\\bsweets\\b|chocolat|\\bmeals?\\b|\\bdragon\\b|feast|\\bfry\\b|\\bspice|tortellini|carvery|\\bplaka\\b|smokehouse|pizzas|\\bcafeteria|\\bkos\\b|lekker|eet\\b|toasted|\\bwings\\b|resturant|panaroti|m[ou]chachos|del forno|\\bscoops\\b|lemongrass|sakura|cappuc+h?ino|tandoori|mc ?donald|simply asia|munch\\b|fishaway|rocomam+as|j(oh|ho)n dor(y|ies|ys)|primi pia|doppio zero|terrazza|\\badega\\b|mastrantonio|codfather|steakhouse|turn ?'?n'? ?tender|hello tomato|\\bdosa\\b|\\bhut\\b|\\bmelt\\b|caramel|\\bgood taste|\\bthe raj\\b|zoë|\\bcasa\\b|nandos|wakaberry"), ('Fuel & Automotive', 'car ?wash|carwash|\\bauto|motors?\\b|motorworld|tyres?\\b|\\btires?\\b|spares|parts\\b|onderdele|iveco|best ?drive|europcar|\\bavis\\b|\\bbudget (car|rent)|filters\\b|fitment|panel ?beat|mechanic|garage|\\bengen\\b|\\bsasol\\b|\\bshell\\b|caltex|\\bbp\\b|totalenergies|\\btotal\\b|astron|fuel|filling station|service station|petrol|vulstasie|toyota|\\bford\\b|volkswagen|\\bvw\\b|nissan|hyundai|\\bkia\\b|isuzu|mercedes|\\bbmw\\b|suzuki|mahindra|renault|haval|chery|car (hire|rental|service|sales)|exhaust|batter(y|ies)|midas|supa ?quick|tiger wheel|\\bhi-?q\\b|towing|driveline|easigas|\\bgas\\b|\\blpg\\b|motorcycle|bikes?\\b|cycles?\\b|car ?(dealer|mart)|automark|truck|diesel|scrap'), ('Health & Pharmacy', 'pharma|apteek|dis-?chem|dischem|clicks|clinic|kliniek|medical|medicare|mediclinic|netcare|intercare|life healthcare|hospital|hospitaal|doctor|\\bdr\\b\\.?|dentist|\\bdental|tandarts|optometr|optician|optical|spec-?savers|vision ?works|alpha ?pharm|biokinetic|\\bsanbs\\b|blood|maymed|\\beye ?(care|clinic)|physio|\\bhealth|surgery|chiropract|psycholog|radiolog|pathcare|lancet|ampath|hospice|frail care|\\bgp\\b|homeopath|audiolog|dietitian|\\bmedi'), ('Fitness & Sports', '\\bgym\\b|gymnas|fitness|virgin active|planet fitness|swimming|swim\\b|\\bpool\\b|squash|tennis|golf|\\bsports?\\b|sportgronde|sportklub|bowling|\\bbowls\\b|rolbal|cricket|rugby|soccer|football|netball|crossfit|yoga|pilates|martial|karate|judo|boxing|climbing|stadium|athletic|cycling club|equestrian|riding (school|club)|\\bpolo\\b|workit|shooting|archery|skate|trampoline|dance|dans\\b|aquatic|motorsport|raceway|go-?kart|paintball|\\barena\\b'), ('Groceries & Supermarkets', "supermarket|super ?market|spuermarket|\\bspar\\b|superspar|kwikspar|shoprite|checkers|pick ?n'? ?pay|\\bpnp\\b|\\bok (grocer|foods|minimark|express|value)|foodzone|usave|\\bboxer\\b|food lover|fruit ?(&|and|n) ?veg|greengrocer|superette|grocer|cash ?(&|and|n) ?carry|wholesale|butcher|buthery|slaghuis|\\bmeat|\\bmarket\\b|\\bmarkt\\b|vleismark|slagplek|u-?save|mini ?mark|general dealer|algemene handelaar|trading store|woolworths|save ?mor|seven ?eleven|7-?eleven|8 till late|spaza|kontant|\\bwinkel\\b|cooperative|\\bco-?op\\b|dairy|\\bfresh\\b|fruit"), ('Hardware, Building & Farm Supplies', 'hardware|ysterware|\\bbuild|builders|cashbuild|cash build|timber|plumb|electric|\\bpaint|steel|glass\\b|aluminium|\\bbricks?\\b|\\bcement|\\broof|construction|roofing|\\btiles?\\b|engineering|welding|fencing|ceramic|sanitary|irrigation|solar|pool ?shop|landbou|agri|\\bfeeds?\\b|veevoer|tool ?hire|\\btools?\\b|plant hire|\\bsaw ?mill|sawmill|blinds\\b|doors?\\b|windows?\\b|kitchens? (and|&) |cupboards|joinery|\\bnwk\\b|\\bvkb\\b|obaro|senwes|\\bbkb\\b|\\bovk\\b|\\bgwk\\b|\\btwk\\b|suidwes|scrap metal'), ('Education & Childcare', 'school|skool|academy|akademie|college|kollege|universit|campus|creche|crèche|pre-?primary|pre-?school|daycare|day care|kleuter|kinder|educare|\\bedu|training|dagsorg|boarding house|kleuterskool|klueterskool|nursary|tutor|learning|montessori|primary|secondary|laerskool|hoërskool|hoerskool|\\bclass(es)?\\b|aftercare|nasorg|little (scholars|professors)|institute|\\blibrary\\b|\\bbiblioteek'), ('Clothing & Retail', 'edgars|mr ?price|\\bpep\\b|ackermans|\\bjet\\b|truworths|foschini|markhams?|cotton on|boutique|fashion|cloth|shoe|jewel|pandora|sportscene|totalsports|\\bexact\\b|identity|\\blegit\\b|\\bgame\\b(?! (lodge|reserve|farm|park|ranch|drive|viewing))|makro|\\bcna\\b|books|bookshop|stationer|gifts?\\b|\\btoys?\\b|cellular|celluar|\\baudio\\b|\\bsound\\b|\\bleather\\b|vodacom|\\bmtn\\b|cell c|telkom|incredible connection|hifi|hi-fi|electronics|computer|\\bphones?\\b|\\bmall\\b|shopping|plaza|\\bstores?\\b|\\bshops?\\b|\\bwinkels?\\b|retail|outlet|\\bpawn|pandwinkel|cash ?converters|cash ?crusaders|lewis|bradlows|russells|beares|ok furniture|furn(iture)?\\b|décor|decor|curtain|carpet|flooring|florist|flowers?\\b|nursery|garden ?cent|sheet street|joshua doore|board city|\\bcollection\\b|\\btailor|optical|\\bcentre\\b|\\bcenter\\b|\\bcomplex\\b|\\bsquare\\b|\\bcrossing\\b|\\bvillage\\b|\\bjunction\\b'), ('Professional & Financial Services', 'attorney|prokureur|lawyer|\\blegal\\b|advocate|accountant|accounting|\\baudit|\\btax\\b|consult|insurance|versekering|financial|finance|\\bbank\\b|\\babsa\\b|\\bfnb\\b|nedbank|standard bank|capitec|african bank|tymebank|\\bloans?\\b|mashonisa|estate agent|properties|property|realty|remax|re/max|pam ?golding|nashua|seeff|architect|surveyor|engineers?\\b|\\boffices?\\b|kantoor|agency|recruit|security|cleaning|courier|printing|\\bprint|signage|\\bdesign|studio|photograph|media|marketing|\\btravel|post ?office|postnet|\\bpty\\b|\\bltd\\b|\\bcc\\b|company|enterprises?|\\bgroup\\b|\\bservices?\\b|solutions|holdings|investments|funeral|avbob|begrafnis|undertaker|laundr|dry ?clean|wishy washy|pest control|\\bhire\\b|rental|storage|\\bit\\b|software|logistics|transport|removals|\\bsaps\\b|police|municipal|department|\\bdepart'), ('Events & Venues', 'venue|wedding|troue|conference|function|\\bevents?\\b|\\bhall\\b|\\bsaal\\b|banquet|chapel|church|\\bkerk\\b|mosque|masjid|temple|synagogue|theatre|teater|cinema|ster-?kinekor|nu ?metro|casino|gallery|museum|amphitheat|auditorium|community cent'), ('Tourism & Recreation', 'game reserve|nature reserve|reserve\\b|\\bparks?\\b|\\bzoo\\b|\\bfarms?\\b|farmhouse|\\bplaas\\b|\\btours?\\b|adventures?|hiking|\\btrails?\\b|4x4|quad|zip ?line|horse|fishing|hengel|angling|\\bdam\\b|river|rivier|waterfall|botanical|heritage|monument|\\bcaves?\\b|safari|wildlife|game (drive|viewing|ranch)|amusement|\\bplay|lookout|view ?point|\\bsprings?\\b|\\bclub\\b|klub|yacht|marina|\\bboat|cruise|observatory|planetarium|\\bgarden')]
_COMPILED = [(s, re.compile(p, re.I)) for s, p in SERVICE_RULES]
SERVICES = sorted({s for s, _ in SERVICE_RULES}) + ['Other']
_COMPILED = [(s, re.compile(p, re.I)) for s, p in SERVICE_RULES]
SERVICES = sorted({s for s, _ in SERVICE_RULES}) + ['Other']

def classify(name):
    n = (name or '').replace('’', "'").replace('´', "'")
    for service, rx in _COMPILED:
        if rx.search(n):
            return service
    return 'Other'

def province_from_filename(filename):
    m = re.search('sa_([a-z]{2,3})_', (filename or '').lower())
    return PROVINCES.get(m.group(1)) if m else None

def parse_coords(r):
    """(lat, lon) from a "coordinates" column ("-26.1,28.0") or from latitude/longitude columns."""
    c = (r.get('coordinates') or '').strip().strip('"')
    try:
        if c:
            a, b = c.split(',')
            return (float(a), float(b))
        return (float(r['latitude']), float(r['longitude']))
    except (ValueError, KeyError, TypeError):
        return None

def in_sa(lat, lon):
    return math.isfinite(lat) and math.isfinite(lon) and (-35.0 <= lat <= -22) and (16 <= lon <= 33)

def normalise(r, default_province=None):
    """Turn a CSV row (new or old format) into the record the app and the map use."""
    ll = parse_coords(r)
    name = (r.get('name') or '').strip()
    if not ll or not name:
        return None
    lat, lon = ll
    service = (r.get('service') or '').strip() or classify(name)
    province = (r.get('province') or '').strip() or default_province or 'Unknown'
    return {'name': name, 'coordinates': f'{lat:.5f},{lon:.5f}', 'location': (r.get('location') or '').strip(), 'precision': (r.get('precision') or '').strip(), 'match_distance_m': (r.get('match_distance_m') or '').strip(), 'province': province, 'service': service, 'latitude': round(lat, 5), 'longitude': round(lon, 5), 'services': service}

def valid(r):
    try:
        return in_sa(float(r['latitude']), float(r['longitude']))
    except (ValueError, KeyError, TypeError):
        return False

def haversine_km(lat1, lon1, lat2, lon2):
    p1, p2 = (math.radians(lat1), math.radians(lat2))
    dp = p2 - p1
    dl = math.radians(lon2 - lon1)
    a = math.sin(dp / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2) ** 2
    return 6371.0088 * 2 * math.asin(math.sqrt(a))

def filtered(data, request):
    """Apply ?province=…&service=… (each can repeat) and ?q= search to a list of SMEs."""
    provs = {p for p in request.GET.getlist('province') if p}
    svcs = {s for s in request.GET.getlist('service') if s}
    if provs:
        data = [r for r in data if r['province'] in provs]
    if svcs:
        data = [r for r in data if r['service'] in svcs]
    q = request.GET.get('q', '').lower().strip()
    if q:
        data = [r for r in data if q in (r['name'] + ' ' + r['location'] + ' ' + r['service'] + ' ' + r['province']).lower()]
    return data

def businesses(request):
    data = filtered([r for r in rows(request.user.company_id) if valid(r)], request)
    try:
        bounds = [float(v) for v in request.GET.get('bbox', '').split(',')]
        if len(bounds) == 4:
            south, west, north, east = bounds
            data = [r for r in data if south <= r['latitude'] <= north and west <= r['longitude'] <= east]
    except ValueError:
        pass
    return jsonify({'count': len(data), 'limit': MAX_SMES, 'businesses': data[:MAX_SMES]})

def filters(request):
    """Provinces and services in the data, with counts, for the filter panel."""
    data = [r for r in rows(request.user.company_id) if valid(r)]
    counts = {}
    for r in data:
        p = counts.setdefault(r['province'], {})
        p[r['service']] = p.get(r['service'], 0) + 1
    provinces = sorted(counts)
    services = sorted({s for p in counts.values() for s in p}, key=lambda s: (s == 'Other', s))
    return jsonify(total=len(data), provinces=provinces, services=services, counts=counts)

def template(request):
    return HttpResponse('name,coordinates,location,precision,match_distance_m,province,service\nExample Coffee Shop,"-25.74790,28.22930","Church Street, Pretoria Central, City of Tshwane, 0002",street,0,Gauteng,Restaurants & Takeaways\n', content_type='text/csv', headers={'Content-Disposition': 'attachment; filename=sa_smes_template.csv'})

def nearby_local(request):
    """SMEs within radius_km of the user's live position, nearest first (respects province/service filters)."""
    try:
        lat = float(request.GET['lat'])
        lon = float(request.GET['lon'])
        radius_km = float(request.GET.get('radius_km', '5'))
        if not (math.isfinite(lat) and math.isfinite(lon) and (-90 <= lat <= 90) and (-180 <= lon <= 180) and (0 < radius_km <= 50)):
            raise ValueError()
    except (KeyError, ValueError):
        return (jsonify(error='Specify lat, lon and radius_km (0–50).'), 400)
    out = []
    dlat = radius_km / 110.574
    dlon = radius_km / (111.32 * max(0.01, math.cos(math.radians(lat))))
    for r in filtered(rows(request.user.company_id), request):
        if not valid(r):
            continue
        a, b = (r['latitude'], r['longitude'])
        if abs(a - lat) > dlat or abs(b - lon) > dlon:
            continue
        d = haversine_km(lat, lon, a, b)
        if d <= radius_km:
            out.append({**r, 'distance_km': round(d, 3)})
    out.sort(key=lambda r: r['distance_km'])
    return jsonify(count=len(out), radius_km=radius_km, businesses=out[:200])
from functools import lru_cache
from time import monotonic
from requests.auth import HTTPBasicAuth
AFRIGIS_BASE = 'https://afrigis.services/business-search'
TOKEN_URL = 'https://auth.afrigis.services/oauth2/token'

def provider(path, params):
    key = setting('AFRIGIS_API_KEY')
    if not key:
        raise ValueError('Configure AfriGIS in Company integrations to use live company lookup.')
    r = requests.get(AFRIGIS_BASE + path, params=params, headers={'Authorization': 'Bearer ' + token(), 'x-api-key': key, 'Accept': 'application/json'}, timeout=25)
    r.raise_for_status()
    return r.json()

def summary(item):
    info = item.get('company_info') or {}
    b = info.get('business_info') or {}
    return {'name': b.get('enterprise_name', ''), 'registration_number': b.get('registration_number', ''), 'status': b.get('enterprise_status', ''), 'enterprise_type': b.get('enterprise_type', ''), 'enterprise_uid': info.get('enterprise_uid', '')}

def details(item):
    info = (item.get('company_info') or {}).get('business_info') or {}
    address = info.get('registered_address_info') or {}
    loc = address.get('location') or {}
    return {'name': info.get('enterprise_name', ''), 'registration_number': info.get('registration_number', ''), 'status': info.get('enterprise_status', ''), 'enterprise_type': info.get('enterprise_type', ''), 'services': info.get('principal_business', ''), 'address': address.get('formatted_address') or info.get('registered_address', ''), 'latitude': loc.get('lat'), 'longitude': loc.get('lng'), 'confidence': (address.get('confidence') or {}).get('description', ''), 'source': 'AfriGIS'}

def status(request):
    return jsonify(configured=bool(setting('AFRIGIS_API_KEY') and (setting('AFRIGIS_ACCESS_TOKEN') or (setting('AFRIGIS_CLIENT_ID') and setting('AFRIGIS_CLIENT_SECRET')))), note='No provider requests until a user clicks search. Never put credentials in browser code.')

def nearby(request):
    try:
        lat = float(request.GET['lat'])
        lon = float(request.GET['lon'])
        radius = float(request.GET.get('radius', '2000'))
        if not (-35 <= lat <= -22 and 16 <= lon <= 33 and (0 < radius <= 20000)):
            raise ValueError()
    except (KeyError, ValueError):
        return (jsonify(error='Specify valid South African lat/lon and radius in metres (1–20000 for this prototype).'), 400)
    try:
        result = provider('/v1/enterprise/nearby', {'latitude': lat, 'longitude': lon, 'radius': radius})
        companies = [summary(r) for r in result.get('result', []) if isinstance(r, dict)]
        return jsonify(count=len(companies), businesses=companies, note='Nearby search returns summaries, not guaranteed coordinates. Use Enrich to fetch geocoded registered addresses.')
    except ValueError as e:
        return (jsonify(error=str(e)), 503)
    except requests.HTTPError as e:
        return (jsonify(error='AfriGIS HTTP ' + str(e.response.status_code) + ': check account access, scope and API key.'), 502)
    except (requests.RequestException, KeyError, TypeError):
        return (jsonify(error='AfriGIS request or response failed.'), 502)

def afrigis_details(request):
    reg = request.GET.get('registration_number', '').strip()
    if not reg or len(reg) > 80:
        return (jsonify(error='registration_number required'), 400)
    try:
        payload = provider('/v1/enterprise/info/business', {'registration_number': reg})
        return jsonify(businesses=[details(r) for r in payload.get('result', []) if isinstance(r, dict)])
    except ValueError as e:
        return (jsonify(error=str(e)), 503)
    except requests.HTTPError as e:
        return (jsonify(error='AfriGIS HTTP ' + str(e.response.status_code)), 502)
    except (requests.RequestException, KeyError, TypeError):
        return (jsonify(error='AfriGIS request failed.'), 502)

def afrigis_search(request):
    name = request.GET.get('name', '').strip()
    reg = request.GET.get('registration_number', '').strip()
    if not (name or reg):
        return (jsonify(error='name or registration_number required'), 400)
    try:
        payload = provider('/v1/enterprise/search', {'name': name} if name else {'registration_number': reg})
        companies = [summary(r) for r in payload.get('result', []) if isinstance(r, dict)]
        return jsonify(count=len(companies), businesses=companies)
    except ValueError as e:
        return (jsonify(error=str(e)), 503)
    except requests.HTTPError as e:
        return (jsonify(error='AfriGIS HTTP ' + str(e.response.status_code)), 502)
    except (requests.RequestException, KeyError, TypeError):
        return (jsonify(error='AfriGIS request failed.'), 502)
_rate_locks = {}

def _polite(name, min_interval=1.1):
    """Block so calls to one free service never exceed ~1 per second across all users."""
    entry = _rate_locks.setdefault(name, {'lock': threading.Lock(), 'last': 0.0})
    with entry['lock']:
        wait = entry['last'] + min_interval - time.monotonic()
        if wait > 0:
            time.sleep(wait)
        entry['last'] = time.monotonic()

def _user_agent():
    return setting('APP_USER_AGENT', 'SA-SME-Explorer/1.0 (set APP_USER_AGENT to include your contact email)')

def _decode_polyline(s, precision=6):
    """Decode a Google-style encoded polyline (Valhalla uses precision 6) to [[lat,lon],...]."""
    coords = []
    i = lat = lon = 0
    f = 10 ** precision
    while i < len(s):
        for which in (0, 1):
            shift = result = 0
            while True:
                b = ord(s[i]) - 63
                i += 1
                result |= (b & 31) << shift
                shift += 5
                if b < 32:
                    break
            d = ~(result >> 1) if result & 1 else result >> 1
            if which == 0:
                lat += d
            else:
                lon += d
        coords.append([lat / f, lon / f])
    return coords

def _route_valhalla(a, b, mode):
    _polite('valhalla')
    body = {'locations': [{'lat': a[0], 'lon': a[1]}, {'lat': b[0], 'lon': b[1]}], 'costing': 'pedestrian' if mode == 'walk' else 'auto', 'units': 'kilometers', 'directions_options': {'units': 'kilometers', 'language': 'en-US'}}
    r = requests.post('https://valhalla1.openstreetmap.de/route', json=body, headers={'User-Agent': _user_agent()}, timeout=25)
    if r.status_code == 400:
        raise LookupError((r.json() or {}).get('error', 'No route found between these points.'))
    r.raise_for_status()
    trip = r.json()['trip']
    coords = []
    steps = []
    for leg in trip['legs']:
        shape = _decode_polyline(leg['shape'])
        base = len(coords)
        coords += shape
        for m in leg.get('maneuvers', []):
            p = shape[min(m.get('begin_shape_index', 0), len(shape) - 1)]
            steps.append({'text': m.get('instruction', ''), 'distance_km': m.get('length', 0), 'lat': p[0], 'lon': p[1]})
    s = trip['summary']
    return {'coords': coords, 'distance_km': s['length'], 'duration_min': s['time'] / 60, 'steps': steps, 'provider': 'Valhalla (OpenStreetMap)'}

def _route_ors(a, b, mode, key):
    profile = 'foot-walking' if mode == 'walk' else 'driving-car'
    r = requests.post(f'https://api.openrouteservice.org/v2/directions/{profile}/geojson', json={'coordinates': [[a[1], a[0]], [b[1], b[0]]], 'units': 'km', 'instructions': True}, headers={'Authorization': key, 'User-Agent': _user_agent()}, timeout=25)
    if r.status_code in (400, 404):
        raise LookupError('No route found between these points.')
    r.raise_for_status()
    feat = r.json()['features'][0]
    coords = [[c[1], c[0]] for c in feat['geometry']['coordinates']]
    steps = []
    for seg in feat['properties'].get('segments', []):
        for st in seg.get('steps', []):
            p = coords[min(st['way_points'][0], len(coords) - 1)]
            steps.append({'text': st.get('instruction', ''), 'distance_km': st.get('distance', 0), 'lat': p[0], 'lon': p[1]})
    s = feat['properties']['summary']
    return {'coords': coords, 'distance_km': s.get('distance', 0), 'duration_min': s.get('duration', 0) / 60, 'steps': steps, 'provider': 'openrouteservice (OpenStreetMap)'}

def route(request):
    try:
        a = (float(request.GET['from_lat']), float(request.GET['from_lon']))
        b = (float(request.GET['to_lat']), float(request.GET['to_lon']))
        mode = request.GET.get('mode', 'drive')
        if mode not in ('walk', 'drive') or not all((-90 <= p[0] <= 90 and -180 <= p[1] <= 180 for p in (a, b))):
            raise ValueError()
    except (KeyError, ValueError):
        return (jsonify(error='from_lat, from_lon, to_lat, to_lon and mode (walk|drive) required.'), 400)
    if mode == 'walk' and haversine_km(*a, *b) > 100:
        return (jsonify(error='That destination is over 100 km away. Switch to Driving.'), 400)
    try:
        key = setting('ORS_API_KEY')
        return jsonify(_route_ors(a, b, mode, key) if key else _route_valhalla(a, b, mode))
    except LookupError as e:
        return (jsonify(error=str(e)), 404)
    except requests.HTTPError as e:
        return (jsonify(error=f'Routing service returned HTTP {e.response.status_code}. Try again shortly.'), 502)
    except (requests.RequestException, KeyError, ValueError, TypeError, IndexError):
        return (jsonify(error='Routing service unavailable. Try again shortly.'), 502)
_geocode_cache = {}

def geocode(request):
    q = request.GET.get('q', '').strip()
    if len(q) < 3 or len(q) > 200:
        return (jsonify(error='Type at least 3 characters.'), 400)
    key = q.lower()
    local = [{'name': r['name'], 'address': r.get('location', ''), 'lat': float(r['latitude']), 'lon': float(r['longitude']), 'source': 'Your SMEs'} for r in rows(request.user.company_id) if valid(r) and key in r.get('name', '').lower()][:5]
    if key not in _geocode_cache:
        try:
            _polite('nominatim')
            r = requests.get('https://nominatim.openstreetmap.org/search', params={'q': q, 'format': 'jsonv2', 'countrycodes': 'za', 'limit': 6, 'addressdetails': 0}, headers={'User-Agent': _user_agent(), 'Accept-Language': 'en'}, timeout=20)
            r.raise_for_status()
            _geocode_cache[key] = [{'name': p.get('name') or p['display_name'].split(',')[0], 'address': p['display_name'], 'lat': float(p['lat']), 'lon': float(p['lon']), 'source': 'OpenStreetMap'} for p in r.json()]
            if len(_geocode_cache) > 2000:
                _geocode_cache.clear()
        except (requests.RequestException, KeyError, ValueError, TypeError):
            if not local:
                return (jsonify(error='Address search unavailable right now. Tap the map to set a destination instead.'), 502)
            return jsonify(results=local)
    return jsonify(results=local + _geocode_cache[key])
