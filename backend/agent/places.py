"""Google Places (New) Text Search discovery.

Default: identity only (no coordinate field is requested; only the chosen
place_id is kept in the conversation). With the DEVELOPMENT flag
CITYLENS_DEV_GOOGLE_PLACES_ANALYSIS, places.location is requested so a selected
place can become an analytical location (see location_flow.resolve_place).
Full records live only in this process for 5 minutes; the browser receives
identity text only.
"""
import json
import math
import re
import threading
import time
from urllib.request import Request, urlopen
from uuid import uuid4

from fastapi import APIRouter, HTTPException, Response
from pydantic import Field
from .models import Model
from .settings import Settings

router=APIRouter(prefix='/api/v1/locations',tags=['User location discovery'])

IDENTITY_FIELDS='places.id,places.displayName,places.formattedAddress,places.googleMapsUri,places.attributions'
LOCATION_FIELDS=IDENTITY_FIELDS.replace('places.formattedAddress,','places.formattedAddress,places.location,')
# San Diego area (same bounds as the independent POI search viewbox).
BOUNDS=dict(south=32.5,north=33.2,west=-117.6,east=-116.8)
SD_ZIP=re.compile(r',\s*CA\s+(9(?:19\d\d|20\d\d|21\d\d))\b')
TOKEN_TTL=300


class SearchRequest(Model):
    text: str=Field(min_length=2,max_length=240)


def valid_point(location):
    """A Places location inside the San Diego bounds, or None. Never fabricated."""
    try:
        latitude,longitude=float(location['latitude']),float(location['longitude'])
    except (KeyError,TypeError,ValueError):
        return None
    if not (math.isfinite(latitude) and math.isfinite(longitude)):
        return None
    if not (BOUNDS['south']<=latitude<=BOUNDS['north'] and BOUNDS['west']<=longitude<=BOUNDS['east']):
        return None
    return latitude,longitude


def in_scope(record):
    """San Diego-area candidates only: a San Diego ZIP in the address, and (when
    coordinates were requested) a point inside the bounds."""
    if not SD_ZIP.search(record['formatted_address']):
        return False
    return record.get('location_requested') is not True or record.get('point') is not None


class PlacesDiscovery:
    def __init__(self):
        self.tokens={}
        self.calls=[]
        self.lock=threading.Lock()

    def search(self,text,key,with_location=False):
        now=time.monotonic()
        with self.lock:
            self.calls=[stamp for stamp in self.calls if now-stamp<60]
            self.tokens={token:value for token,value in self.tokens.items() if now-value[0]<TOKEN_TTL}
            if len(self.calls)>=20 or len(self.tokens)>=200:
                raise HTTPException(429,'Location discovery rate limit reached. Try again later.')
            self.calls.append(now)
        # A location bias is not a restriction; Google honors explicit locality.
        body=dict(textQuery=text,pageSize=5,locationBias={'circle':{'center':{'latitude':32.85,'longitude':-117.23},'radius':35000}})
        request=Request('https://places.googleapis.com/v1/places:searchText',data=json.dumps(body).encode(),method='POST',
            headers={'Content-Type':'application/json','X-Goog-Api-Key':key,
                     'X-Goog-FieldMask':LOCATION_FIELDS if with_location else IDENTITY_FIELDS})
        try:
            with urlopen(request,timeout=10) as response:
                raw=response.read(1_000_001)
            if len(raw)>1_000_000:raise ValueError('Response budget exceeded')
            payload=json.loads(raw)
        except Exception:
            raise HTTPException(503,'Google Places discovery is unavailable. Use an independently sourced address or select a point.') from None
        return self.present(payload,text,with_location)

    def present(self,payload,original_text='',with_location=False):
        records=[]
        for row in payload.get('places',[])[:5] if isinstance(payload,dict) else []:
            if not isinstance(row,dict) or not isinstance(row.get('id'),str):continue
            record=dict(place_id=row['id'],name=(row.get('displayName') or {}).get('text',''),
                formatted_address=row.get('formattedAddress',''),google_maps_uri=row.get('googleMapsUri'),
                attributions=row.get('attributions',[]),location_requested=with_location,
                point=valid_point(row.get('location') or {}) if with_location else None)
            records.append(record)
        kept=[r for r in records if in_scope(r)]
        token=uuid4().hex
        with self.lock:
            self.tokens[token]=(time.monotonic(),{r['place_id']:r for r in kept},original_text.casefold())
        # Browser payload: identity text only, never coordinates.
        candidates=[dict(place_id=r['place_id'],name=r['name'],formatted_address=r['formatted_address'],
            google_maps_uri=r['google_maps_uri'],attributions=r['attributions'],source='Google Maps',
            precision='discovery_only') for r in kept]
        return dict(search_token=token,candidates=candidates,excluded_outside_san_diego=len(records)-len(kept),
            coordinate_policy=('Development mode: a selected place is geocoded independently from its address when possible, '
                               'otherwise its Google coordinates are used (requires usage-rights review).' if with_location else
                               'Independent coordinates or an independently selected point are required. Google addresses and coordinates are not forwarded to analysis or saved.'))

    def record(self,token,place_id,texts):
        """The server-side record of a fresh choice, or None when expired/foreign."""
        allowed={t.casefold() for t in texts if t}
        with self.lock:
            stamp,records,text=self.tokens.get(token,(0,{},''))
            if time.monotonic()-stamp>=TOKEN_TTL or place_id not in records or text not in allowed:
                return None
            return dict(records[place_id])

    def validate_choice(self,token,place_id,original_text):
        return self.record(token,place_id,[original_text]) is not None


discovery=PlacesDiscovery()


def places_query(address,source_text):
    """The user's own location expression plus the city/state/ZIP they stated
    right after it ("Bastyr University San Diego, CA 92121")."""
    text=(address.location_text or address.source_quote).strip()
    at=source_text.find(address.source_quote)
    tail=source_text[at+len(address.source_quote):at+len(address.source_quote)+60] if at>=0 else ''
    context=re.match(r'[\s,]*((?:san\s+diego|la\s+jolla)\b)?[\s,]*((?:ca|california)\b)?[\s,]*(\d{5})?',tail,re.I)
    parts=[text]
    if context and (context[1] or context[3]):
        parts.append(', '.join(x for x in [context[1],context[2] and 'CA',context[3]] if x).replace('CA, ','CA '))
    return ', '.join(parts)


STOP={'the','of','at','and','apartments','apartment','apts','san','diego','ca','california','usa'}


def name_tokens(text):
    return {t for t in re.findall(r'[a-z0-9]+',text.casefold()) if t not in STOP and not re.fullmatch(r'\d{5}',t)}


def auto_selectable(candidates,address,source_text):
    """Explicit auto-selection rule. Returns the single candidate or None.

    Exactly one San Diego-area candidate, every distinctive word of the user's
    place name appears in the candidate's name, and a ZIP the user stated
    appears in the candidate's address."""
    if len(candidates)!=1:
        return None
    candidate=candidates[0]
    wanted=name_tokens(address.location_text or address.source_quote)
    if not wanted or not wanted<=name_tokens(candidate['name']):
        return None
    for zip_code in re.findall(r'\b(9\d{4})\b',source_text):
        if zip_code not in candidate['formatted_address']:
            return None
    return candidate


@router.post('/search')
def search(request:SearchRequest,response:Response):
    response.headers['Cache-Control']='no-store'
    settings=Settings.from_env()
    if not settings.google_places_api_key:raise HTTPException(503,'Google Places is not configured. Use an independent address or select a point.')
    return discovery.search(request.text,settings.google_places_api_key,settings.dev_google_places_analysis)
